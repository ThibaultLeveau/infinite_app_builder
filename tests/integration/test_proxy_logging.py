import base64
import os
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from uuid import uuid4

import pytest

pytestmark = pytest.mark.integration


def docker(*args):
    return (
        subprocess.run(["docker", *args], capture_output=True, check=True, timeout=30)
        .stdout.decode()
        .strip()
    )


def test_callback_log_exclusion_precedes_authentication(tmp_path):
    image = os.environ.get("DEVLOOP_TEST_CADDY_IMAGE")
    if not image:
        pytest.skip("Run make integration with disposable Caddy")
    assert image == "caddy:2.11.4"
    name = "devloop-proxy-test-" + uuid4().hex[:12]
    network = name + "-network"
    password = "synthetic-test-password"
    hashed = docker(
        "run", "--rm", "--network", "none", image, "caddy", "hash-password", "--plaintext", password
    )
    logging = Path("deploy/devloop-logging.caddy").read_text()
    (tmp_path / "Caddyfile").write_text(
        "{\n admin off\n auto_https off\n}\n:80 {\n"
        + logging
        + "\n log {\n output stdout\n format json\n }\n"
        + " route {\n basic_auth {\n synthetic "
        + hashed
        + '\n }\n respond "ready"\n }\n}\n'
    )
    docker("network", "create", "--internal", network)
    try:
        docker(
            "run",
            "-d",
            "--name",
            name,
            "--network",
            network,
            "--mount",
            f"type=bind,src={tmp_path / 'Caddyfile'},dst=/etc/caddy/Caddyfile,readonly",
            image,
        )
        address = docker(
            "inspect", "--format", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", name
        )
        assert not docker("port", name)
        base = f"http://{address}"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        def request(path, authenticated=False):
            headers = {}
            if authenticated:
                headers["Authorization"] = (
                    "Basic " + base64.b64encode(f"synthetic:{password}".encode()).decode()
                )
            try:
                with opener.open(
                    urllib.request.Request(base + path, headers=headers), timeout=10
                ) as response:
                    return response.status
            except urllib.error.HTTPError as error:
                return error.code

        for _ in range(30):
            try:
                if request("/startup") == 401:
                    break
            except OSError:
                time.sleep(0.1)
        for authenticated in (False, True):
            expected = 200 if authenticated else 401
            assert (
                request(
                    "/settings/connect/github/return?code=synthetic-secret-code&state=synthetic-state",
                    authenticated,
                )
                == expected
            )
            assert request("/settings?probe=ordinary-control", authenticated) == expected
        time.sleep(0.2)
        logs = docker("logs", name)
        assert "ordinary-control" in logs
        assert "synthetic-secret-code" not in logs
        assert "synthetic-state" not in logs
        assert "/settings/connect/github/return" not in logs
    finally:
        subprocess.run(["docker", "rm", "-fv", name], capture_output=True, timeout=30)
        subprocess.run(["docker", "network", "rm", network], capture_output=True, timeout=30)
