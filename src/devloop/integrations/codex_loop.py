"""Native persistent Codex Goals with only isolated application-owned tools."""

from collections import deque

from devloop.agents.loop import ENVIRONMENT, TOOLS, VERIFICATION, goal_prompt, plan_prompt
from devloop.integrations.codex import RPC, TEXT_FRAGMENTS, turn_failure
from devloop.integrations.common import ConnectionFailure


class GoalRPC(RPC):
    def __init__(self, process, progress):
        super().__init__(process, progress)
        self.events = deque(maxlen=32)
        self.max_received_bytes = float("inf")  # The session has no lifetime output/usage ceiling.
        self.goal = {}
        self.answer = ""

    def handle(self, value):
        method, params = value.get("method"), value.get("params", {})
        if method == "item/tool/call" and "id" in value:
            if params.get("threadId") != self.thread_id or params.get("tool") not in (
                "devloop_run",
                "devloop_image",
            ):
                raise ConnectionFailure("Codex requested an unsupported tool.")
            tool = "run" if params["tool"] == "devloop_run" else "image"
            result = self.progress.tool(
                tool, params["arguments"], params["turnId"] + ":" + params["callId"]
            )
            content = [{"type": "inputText", "text": result.get("text", "")}]
            if result.get("image"):
                content.append({"type": "inputImage", "imageUrl": result["image"]})
            self.send(
                {
                    "id": value["id"],
                    "result": {"success": result.get("success", False), "contentItems": content},
                }
            )
            return
        if "id" in value and method:
            self.send(
                {
                    "id": value["id"],
                    "error": {
                        "code": -32601,
                        "message": "Only isolated project tools are available",
                    },
                }
            )
            raise ConnectionFailure("Codex requested a tool outside the project container.")
        if method == "thread/tokenUsage/updated" and params.get("threadId") == self.thread_id:
            usage = params.get("tokenUsage", {}).get("total", {}).get("totalTokens")
            if isinstance(usage, int) and not isinstance(usage, bool) and usage >= self.usage:
                self.usage = usage
                self.progress.model_usage(usage, self.thread_id)
            return
        if method == "thread/goal/updated" and params.get("threadId") == self.thread_id:
            self.goal = params.get("goal") or {}
            self.progress.update(goal=self.goal.get("status"))
            return
        if method in ("item/started", "item/completed"):
            item = params.get("item", {})
            if (
                item.get("type") == "mcpToolCall"
                and item.get("server") == "codex"
                and item.get("tool")
                in (
                    "exec",
                    "wait",
                    "get_goal",
                    "update_goal",
                )
            ):
                return  # Native JS dispatcher/Goal bookkeeping; no host environment exists.
            if item.get("type") not in (
                "agentMessage",
                "userMessage",
                "reasoning",
                "plan",
                "dynamicToolCall",
                "contextCompaction",
                "functionCallOutput",
                "sleep",  # Interruptible clock wait; no execution environment is involved.
            ):
                raise ConnectionFailure(
                    "Codex attempted execution outside the isolated project tools."
                )
            if (
                method == "item/completed"
                and params.get("threadId") == self.thread_id
                and item.get("type") == "agentMessage"
                and item.get("phase") in (None, "final_answer")
            ):
                self.answer = item.get("text", "")[-12000:]
            return
        if method in TEXT_FRAGMENTS:
            return
        # Keep terminal/control notifications; never accumulate hours of reasoning/tool deltas.
        if method in ("turn/completed", "turn/started", "thread/status/changed"):
            self.events.append(value)

    def wait(self, method, seconds, predicate=lambda _: True):
        import time

        deadline = None if seconds is None else time.monotonic() + seconds
        while True:
            for value in list(self.events):
                if value.get("method") == method and predicate(value.get("params", {})):
                    self.events.remove(value)
                    return value.get("params", {})
            self.handle(self.receive(deadline))


class CodexLoop:
    def __init__(self, codex):
        self.codex = codex

    def run(self, claim, progress):
        cycle, stage = claim["cycle"], claim["job"]["stage"]
        planning = stage == "plan"
        with self.codex.client(progress, goal=not planning, rpc_type=GoalRPC) as (rpc, workspace):
            catalog = rpc.call("model/list", {"limit": 100}).get("data", [])
            model = next((m for m in catalog if m["model"] == cycle["config"]["model"]), None)
            if model is None or "xhigh" not in {
                e["reasoningEffort"] for e in model.get("supportedReasoningEfforts", [])
            }:
                raise ConnectionFailure(
                    "The connected model does not offer extra-high reasoning. Choose a "
                    "compatible model in Connections."
                )
            options = {
                "model": model["model"],
                "cwd": workspace,
                "sandbox": "read-only",
                "approvalPolicy": "never",
                "config": {"model_reasoning_effort": "xhigh"},
            }
            if cycle.get("thread_id") and not planning:
                thread = rpc.call(
                    "thread/resume",
                    {**options, "threadId": cycle["thread_id"], "excludeTurns": True},
                )["thread"]["id"]
            else:
                thread = rpc.call(
                    "thread/start",
                    {
                        **options,
                        "ephemeral": planning,
                        "environments": [],
                        "baseInstructions": "Choose one useful product feature."
                        if planning
                        else ENVIRONMENT,
                        "dynamicTools": [] if planning else TOOLS,
                    },
                )["thread"]["id"]
                if not planning:
                    progress.update(thread=thread)
            rpc.thread_id = thread
            if planning:
                prompt = plan_prompt(cycle)
            else:
                goal = rpc.call("thread/goal/get", {"threadId": thread}).get("goal")
                if not goal:
                    rpc.call(
                        "thread/goal/set",
                        {
                            "threadId": thread,
                            "objective": cycle["context"].get("priority") or cycle["feature"],
                            "status": "active",
                        },
                    )
                else:
                    rpc.call("thread/goal/set", {"threadId": thread, "status": "active"})
                prompt = goal_prompt(cycle)
                if cycle["context"].get("correction"):
                    prompt += (
                        "\nLa vérification de la release a trouvé ceci :\n"
                        + cycle["context"]["correction"]
                    )
            rpc.call(
                "turn/start",
                {
                    "threadId": thread,
                    "effort": "xhigh",
                    "environments": [],
                    "input": [{"type": "text", "text": prompt, "text_elements": []}],
                },
            )
            while True:
                event = rpc.wait("turn/completed", None, lambda p: p.get("threadId") == thread)
                terminal = event["turn"]
                if terminal.get("status") != "completed":
                    raise turn_failure(terminal)
                if planning:
                    return {"feature": rpc.answer.strip(), "tokens": rpc.usage}
                goal = rpc.call("thread/goal/get", {"threadId": thread}).get("goal") or {}
                progress.update(goal=goal.get("status"))
                if goal.get("status") == "complete":
                    result = progress.tool("export", {})
                    if not result.get("success"):
                        raise ConnectionFailure(
                            result.get("text", "Cannot read completed project files.")
                        )
                    return {
                        "goal_status": "complete",
                        "files": result["files"],
                        "summary": rpc.answer,
                        "tokens": rpc.usage,
                    }
                if goal.get("status") in ("blocked", "paused", "budgetLimited", "usageLimited"):
                    raise ConnectionFailure(
                        "Codex stopped: " + (rpc.answer or goal.get("status", "unknown"))[:1500]
                    )
                # Goals normally continue themselves; do not start a competing turn.
                state = rpc.call("thread/read", {"threadId": thread})["thread"].get("status", {})
                if state.get("type") != "active":
                    rpc.call(
                        "turn/start",
                        {
                            "threadId": thread,
                            "effort": "xhigh",
                            "environments": [],
                            "input": [
                                {
                                    "type": "text",
                                    "text": "Poursuis le même objectif à partir du travail et des "
                                    "résultats déjà obtenus. " + VERIFICATION,
                                    "text_elements": [],
                                }
                            ],
                        },
                    )
