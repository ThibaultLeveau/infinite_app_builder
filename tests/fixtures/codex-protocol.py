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
    if method == "account/login/start":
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
        result = {
            "data": [
                {
                    "model": "synthetic-model",
                    "displayName": "Synthetic model",
                    "isDefault": True,
                    "hidden": False,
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
        emit(
            {
                "method": "item/completed",
                "params": {
                    "item": {
                        "type": "agentMessage",
                        "text": json.dumps(live["output"]) if live else "Synthetic response",
                    }
                },
            }
        )
        emit(
            {
                "method": "turn/completed",
                "params": {
                    "turn": {
                        "id": "synthetic-turn",
                        "status": "failed" if (home / "fail-response").exists() else "completed",
                    }
                },
            }
        )
