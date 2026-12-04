#!/usr/bin/env python3
"""Synthetic stdio provider for protocol tests only; never used by the application."""

import json
import os
import sys
import time
from pathlib import Path

if "--version" in sys.argv:
    print("codex-cli 0.155.0")
    raise SystemExit(0)

assert "DEVLOOP_DATABASE_URL" not in os.environ
home = Path(os.environ["CODEX_HOME"])
config = (home / "config.toml").read_text()
assert "shell_tool = false" in config and "hooks = false" in config
assert "multi_agent = false" in config and 'web_search = "disabled"' in config


def emit(value):
    print(json.dumps(value), flush=True)


for line in sys.stdin:
    request = json.loads(line)
    method = request.get("method")
    if method == "initialized":
        continue
    result = {}
    if method == "initialize":
        suppressed = request["params"]["capabilities"]["optOutNotificationMethods"]
        assert "item/agentMessage/delta" in suppressed
        assert not {"item/completed", "turn/completed", "thread/tokenUsage/updated"} & set(
            suppressed
        )
    elif method == "account/login/start":
        result = {
            "type": "chatgptDeviceCode",
            "loginId": "synthetic-login",
            "verificationUrl": "https://auth.openai.com/codex/device",
            "userCode": "TEST-1234",
        }
        (home / "signed-in").touch()
    elif method == "account/read":
        result = {
            "account": {"type": "chatgpt", "email": "operator@example.invalid", "planType": "test"}
            if (home / "signed-in").exists()
            else None
        }
    elif method == "account/logout":
        (home / "signed-in").unlink(missing_ok=True)
    elif method == "model/list":
        live = (
            json.loads((home / "live-output.json").read_text())
            if (home / "live-output.json").exists()
            else {}
        )
        result = {
            "data": [
                {
                    "model": "synthetic-model",
                    "displayName": "Synthetic model",
                    "isDefault": True,
                    "hidden": False,
                    **(
                        {}
                        if live.get("omit_efforts")
                        else {
                            "defaultReasoningEffort": live.get("default_effort", "low"),
                            "supportedReasoningEfforts": [
                                {"reasoningEffort": effort}
                                for effort in live.get("efforts", ["low", "medium"])
                            ],
                        }
                    ),
                }
            ]
        }
    elif method == "thread/start":
        assert request["params"]["ephemeral"] is True
        assert request["params"]["sandbox"] == "read-only"
        result = {"thread": {"id": "synthetic-thread"}}
    elif method == "turn/start":
        if "outputSchema" not in request["params"]:
            assert (
                request["params"]["input"][0]["text"]
                == "Reply exactly: DevLoop connection verified."
            )
        else:
            assert request["params"]["outputSchema"]["additionalProperties"] is False
        result = {"turn": {"id": "synthetic-turn"}}
    emit({"id": request["id"], "result": result})
    if method == "account/login/start":
        if (home / "slow-login").exists():
            time.sleep(8)
        emit(
            {
                "method": "account/login/completed",
                "params": {"loginId": "synthetic-login", "success": True},
            }
        )
    elif method == "turn/start":
        live = (
            json.loads((home / "live-output.json").read_text())
            if (home / "live-output.json").exists()
            else None
        )
        if live:
            if "expected_effort" in live:
                assert request["params"].get("effort") == live["expected_effort"]
            if "expect_images" in live:
                inputs = request["params"]["input"]
                assert [i["url"] for i in inputs if i["type"] == "image"] == live["expect_images"]
                assert "data:image" not in inputs[0]["text"]
            # Deliberately send fragments despite opt-out, modelling queued/legacy
            # notifications. The complete structured response below is authoritative.
            for index in range(live.get("deltas", 0)):
                emit(
                    {
                        "method": "item/agentMessage/delta"
                        if index % 2
                        else "item/reasoning/summaryTextDelta",
                        "params": {"delta": "x" * live.get("fragment_size", 400)},
                    }
                )
        if live and live.get("request"):
            emit({"id": 800, "method": "item/agentMessage/delta", "params": {}})
            continue
        if live and live.get("tool"):
            emit({"method": "item/started", "params": {"item": {"type": "commandExecution"}}})
            continue
        if live and live.get("tokens"):
            emit(
                {
                    "method": "thread/tokenUsage/updated",
                    "params": {
                        "threadId": "synthetic-thread",
                        "turnId": "synthetic-turn",
                        "tokenUsage": {"total": {"totalTokens": live["tokens"]}},
                    },
                }
            )
        for notification in (live or {}).get("notifications", []):
            emit(notification)
        if live and live.get("disconnect"):
            raise SystemExit(7)
        if live and live.get("stall"):
            time.sleep(10)
        if live and live.get("delay_seconds"):
            time.sleep(live["delay_seconds"])
        items = live.get("answer_items") if live else None
        for index, item in enumerate(
            items
            if items is not None
            else [{"text": json.dumps(live["output"]) if live else "DevLoop connection verified."}]
        ):
            emit(
                {
                    "method": "item/completed",
                    "params": {
                        "threadId": "synthetic-thread",
                        "turnId": "synthetic-turn",
                        "item": {"type": "agentMessage", "id": f"answer-{index}", **item},
                    },
                }
            )
        if live and live.get("disconnect_after_answer"):
            raise SystemExit(7)
        if live and live.get("completion_delay"):
            time.sleep(live["completion_delay"])
        emit(
            {
                "method": "turn/completed",
                "params": {
                    "threadId": "synthetic-thread",
                    "turn": {
                        "id": "synthetic-turn",
                        "items": (live or {}).get("terminal_items", []),
                        "status": "failed"
                        if (home / "fail-response").exists() or (live and live.get("failed"))
                        else "completed",
                        "error": live.get("turn_error") if live else None,
                    },
                },
            }
        )
