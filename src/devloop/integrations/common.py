"""Bounded provider I/O with fixed destinations and safe, actionable errors."""

import json
import os
import selectors
import signal
import subprocess
import time
import urllib.error
import urllib.request


class ConnectionFailure(Exception):
    """Only explicitly authored messages may reach the UI; never provider exceptions."""


class Cancelled(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def github_request(path, token=None, body=None, *, missing_ok=False, method=None):
    if not path.startswith("/") or path.startswith("//"):
        raise ValueError("Fixed GitHub API paths required")
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "DevLoop-Connections",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        "https://api.github.com" + path,
        headers=headers,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
    )
    deadline = time.monotonic() + 15
    try:
        with urllib.request.build_opener(NoRedirect, urllib.request.ProxyHandler({})).open(
            request, timeout=8
        ) as response:
            data = bytearray()
            while len(data) <= 2_000_000:
                if time.monotonic() >= deadline:
                    raise ConnectionFailure("GitHub timed out. Retry the connection check.")
                chunk = response.read1(min(65536, 2_000_001 - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
            if len(data) > 2_000_000:
                raise ConnectionFailure("GitHub returned too much data for this bounded operation.")
            return json.loads(data)
    except urllib.error.HTTPError as error:
        if error.code == 401:
            raise ConnectionFailure(
                "GitHub authorization expired or was revoked. Reconnect your App."
            ) from None
        if error.code in (403, 429):
            raise ConnectionFailure(
                "GitHub denied access or reached its rate limit. Check App permissions, then retry."
            ) from None
        if error.code in (404, 409) and missing_ok and body is None:
            return None
        if error.code == 404:
            raise ConnectionFailure(
                "GitHub could not find this App or repository. Check its installation access."
            ) from None
        raise ConnectionFailure(
            "GitHub could not complete this request. Retry setup shortly."
        ) from None
    except (OSError, ValueError):
        raise ConnectionFailure("GitHub is unreachable. Check the connection and retry.") from None


def command(arguments, *, timeout=15, include_stderr=False, input_data=None, progress=None):
    """No shell; enforce an absolute deadline and a 64 KiB output limit."""
    process = subprocess.Popen(
        arguments,
        stdin=subprocess.PIPE if input_data is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT if include_stderr else subprocess.DEVNULL,
        start_new_session=True,
        env={"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C"},
    )
    output = bytearray()
    deadline = time.monotonic() + timeout
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            pending = memoryview(input_data or b"")
            if input_data is not None:
                os.set_blocking(process.stdin.fileno(), False)
                if pending:
                    selector.register(process.stdin, selectors.EVENT_WRITE)
                else:
                    process.stdin.close()
            while time.monotonic() < deadline:
                if progress:
                    progress.check()
                for key, _ in selector.select(
                    timeout=min(0.2, max(0, deadline - time.monotonic()))
                ):
                    if key.fileobj is process.stdin:
                        size = os.write(process.stdin.fileno(), pending[:8192])
                        pending = pending[size:]
                        if not pending:
                            selector.unregister(process.stdin)
                            process.stdin.close()
                        continue
                    chunk = os.read(process.stdout.fileno(), 65536)
                    if not chunk:
                        return process.wait(timeout=max(0.01, deadline - time.monotonic())), bytes(
                            output
                        )
                    output.extend(chunk)
                    if len(output) > 65536:
                        raise ConnectionFailure("The server returned an unexpected response.")
        raise subprocess.TimeoutExpired(arguments, timeout)
    except subprocess.TimeoutExpired:
        raise ConnectionFailure(
            "Connection timed out. Check the server address and firewall."
        ) from None
    finally:
        if process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        process.wait()
        process.stdout.close()
        if process.stdin is not None and not process.stdin.closed:
            process.stdin.close()


def connected(details, **extra):
    return {"status": "connected", "message": "Connection verified.", "details": details, **extra}
