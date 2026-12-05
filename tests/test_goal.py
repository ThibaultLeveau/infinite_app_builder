"""Native Goal resumption and the credential-free dynamic tool contract."""

from collections import deque
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from devloop.agents.loop import goal_prompt, plan_prompt
from devloop.integrations.codex_loop import CodexLoop, GoalRPC
from devloop.integrations.common import ConnectionFailure
from devloop.workflow.loop import advance, digest


class Progress:
    def __init__(self):
        self.updates, self.calls = [], []

    def update(self, **data):
        self.updates.append(data)

    def tool(self, tool, args, key=None):
        self.calls.append((tool, args, key))
        return {
            "success": True,
            "text": "checked",
            "files": {"index.html": "<main>Done</main>"},
            "image": "data:image/png;base64,synthetic",
        }

    def model_usage(self, tokens, thread=None):
        self.updates.append((tokens, thread))


class Protocol:
    def __init__(self, resumed):
        self.calls = []
        self.usage = 14
        self.answer = "Goal verified in the browser"
        self.goal = {"status": "active"} if resumed else None

    def call(self, method, params):
        self.calls.append((method, params))
        if method == "model/list":
            return {
                "data": [
                    {
                        "model": "synthetic",
                        "supportedReasoningEfforts": [{"reasoningEffort": "xhigh"}],
                    }
                ]
            }
        if method in ("thread/start", "thread/resume"):
            return {"thread": {"id": "same-thread"}}
        if method == "thread/goal/set":
            self.goal = {"status": "active"}
        if method == "thread/goal/get":
            return {"goal": self.goal}
        return {}

    def wait(self, *args):
        self.goal = {"status": "complete"}
        return {"turn": {"status": "completed"}}


@pytest.mark.parametrize("resumed", [False, True])
@pytest.mark.parametrize("priority", ["", "Ajouter une course à deux joueurs"])
def test_goal_uses_xhigh_no_budget_and_resumes_thread(resumed, priority):
    rpc = Protocol(resumed)

    @contextmanager
    def client(progress, **options):
        assert options == {"goal": True, "rpc_type": GoalRPC}
        yield rpc, "/empty-connector-workspace"

    cycle = {
        "config": {"model": "synthetic"},
        "objective": "Create a garden",
        "feature": "Make mowing playable",
        "context": {"correction": "Fix movement", "priority": priority},
        "thread_id": "same-thread" if resumed else None,
    }
    progress = Progress()
    result = CodexLoop(SimpleNamespace(client=client)).run(
        {"cycle": cycle, "job": {"stage": "develop"}}, progress
    )
    assert result["goal_status"] == "complete" and "index.html" in result["files"]
    methods = dict(rpc.calls)
    assert ("thread/resume" in methods) == resumed
    assert "tokenBudget" not in methods["thread/goal/set"]
    assert methods["turn/start"]["effort"] == "xhigh"
    assert methods["turn/start"]["environments"] == []
    assert "Fix movement" in methods["turn/start"]["input"][0]["text"]
    if priority:
        assert priority in methods["turn/start"]["input"][0]["text"]
    if not resumed:
        assert methods["thread/goal/set"]["objective"] == (priority or cycle["feature"])
        assert methods["thread/start"]["environments"] == []
        assert methods["thread/start"]["ephemeral"] is False
        assert {t["name"] for t in methods["thread/start"]["dynamicTools"]} == {
            "devloop_run",
            "devloop_image",
        }
    assert progress.calls[0][0] == "export"
    # The complete objective remains in turn context even beyond the Goal's short feature.
    assert ("X" * 4000) in goal_prompt({**cycle, "objective": "X" * 4000})


def test_planning_uses_the_original_priority_instead_of_choosing_another_subject():
    cycle = {"objective": "Un jardin", "feature": "Un résumé incomplet", "context": {}}
    assert "Choisis la prochaine fonctionnalité" in plan_prompt(cycle)
    priority = "Une course à deux joueurs\n" + "é" * 3900
    cycle["context"] = {"priority": priority, "recent_releases": ["Tondre le jardin"]}
    prompt = plan_prompt(cycle)
    assert priority in prompt and "Tondre le jardin" in prompt
    assert "ne la remplace pas" in prompt
    assert "Choisis la prochaine fonctionnalité" not in prompt
    assert priority in goal_prompt(cycle)


def test_dynamic_tools_bridge_results_and_reject_native_or_foreign_tools():
    rpc = object.__new__(GoalRPC)
    rpc.thread_id = "owned"
    rpc.progress = Progress()
    sent = []
    rpc.send = sent.append
    rpc.events = deque(maxlen=32)
    request = {
        "id": 9,
        "method": "item/tool/call",
        "params": {
            "threadId": "owned",
            "turnId": "turn",
            "callId": "call",
            "tool": "devloop_image",
            "arguments": {"path": "/tmp/page.png"},
        },
    }
    rpc.handle(request)
    assert rpc.progress.calls == [("image", {"path": "/tmp/page.png"}, "turn:call")]
    assert sent[0]["result"]["contentItems"][1]["type"] == "inputImage"
    for params in (
        {**request["params"], "threadId": "foreign"},
        {**request["params"], "tool": "exec_command"},
    ):
        with pytest.raises(ConnectionFailure):
            rpc.handle({**request, "params": params})
    with pytest.raises(ConnectionFailure):
        rpc.handle({"method": "item/started", "params": {"item": {"type": "commandExecution"}}})
    for _ in range(5000):
        rpc.handle({"method": "thread/status/changed"})
    assert len(rpc.events) == 32  # Long sessions don't accumulate every protocol event.


def test_native_clock_wait_preserves_goal_without_enabling_host_execution():
    rpc = object.__new__(GoalRPC)
    rpc.thread_id = "owned"
    rpc.progress = Progress()
    rpc.events = deque(maxlen=32)
    sent = []
    rpc.send = sent.append
    for method in ("item/started", "item/completed"):
        rpc.handle(
            {
                "method": method,
                "params": {
                    "threadId": "owned",
                    "item": {"type": "sleep", "id": "clock-wait", "durationMs": 60000},
                },
            }
        )
    terminal = {"threadId": "owned", "turn": {"status": "completed"}}
    rpc.handle({"method": "turn/completed", "params": terminal})
    assert rpc.wait("turn/completed", None) == terminal
    assert not sent and not rpc.progress.calls  # Waiting never dispatches a project command.
    for kind in ("commandExecution", "fileChange", "webSearch", "imageView"):
        with pytest.raises(ConnectionFailure):
            rpc.handle({"method": "item/started", "params": {"item": {"type": kind}}})


def test_release_cannot_accept_a_different_candidate_or_unfinished_goal():
    cycle = SimpleNamespace(context={"candidate": {"index.html": "actual"}}, goal_status="active")
    with pytest.raises(ValueError, match="goal is not complete"):
        advance(cycle, "develop", {"goal_status": "active", "files": {}})
    with pytest.raises(ValueError, match="differ"):
        advance(cycle, "verify", {"passed": True, "source_digest": digest({})})
    cycle.context.update(
        candidate_digest=digest(cycle.context["candidate"]), merge={"merge_sha": "a" * 40}
    )
    with pytest.raises(ValueError, match="public release"):
        advance(
            cycle,
            "deploy",
            {
                "ready": True,
                "https_verified": True,
                "revision": "b" * 40,
                "source_digest": cycle.context["candidate_digest"],
            },
        )
