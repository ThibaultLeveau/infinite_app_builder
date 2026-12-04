"Connector-owned fixed static deployment. Model output is data, never a command."

import base64
import json
import shlex
import urllib.request
from pathlib import Path

from devloop.execution import static_release, static_server
from devloop.integrations.common import ConnectionFailure, NoRedirect
from devloop.integrations.ssh import SSH
from devloop.workflow.loop import digest, sha


class SSHDevelopment:
    def __init__(self, store, transport=None):
        self.transport = transport or SSH(store).transport

    def run(self, claim, progress):
        cycle, job = claim["cycle"], claim["job"]
        config, context = cycle["config"], cycle["context"]
        cp = dict(job["checkpoint"])
        revision = sha(context["merge"]["merge_sha"])
        if (
            context["merge"].get("merged") is not True
            or context["merge"].get("checks_passed") is not True
            or digest(context["candidate"]) != context["candidate_digest"]
        ):
            raise ConnectionFailure("Deployment requires a merged, verified candidate.")
        program = base64.b64encode(Path(static_release.__file__).read_bytes()).decode()
        remote = "python3 -I -c " + shlex.quote(
            "import base64;exec(compile(base64.b64decode("
            + repr(program)
            + "),'<devloop-static-release>','exec'))"
        )
        payload = {
            "project_id": cycle["project_id"],
            "revision": revision,
            "source_digest": context["candidate_digest"],
            "files": context["candidate"],
            "directory": config["directory"],
            "base_path": config["ssh"]["base_path"],
            "port": config["port"],
            "proxy_socket": config.get("proxy_socket", ""),
            "server_source": Path(static_server.__file__).read_text(),
        }

        def execute(action):
            progress.check()
            code, raw = self.transport(
                config["ssh"],
                progress,
                remote,
                timeout=60,
                progress=progress,
                input_data=json.dumps(
                    {**payload, "action": action, **cp}, ensure_ascii=False
                ).encode(),
            )
            if code:
                raise ConnectionFailure(
                    "Static deployment could not be verified. Inspect the selected folder, "
                    "service and saved previous release before reconciling."
                )
            try:
                return json.loads(raw)
            except ValueError:
                raise ConnectionFailure("SSH returned invalid release evidence.") from None

        if "previous_release" not in cp:
            before = execute("inspect")
            cp["previous_release"] = before["previous_release"]
            progress.save(cp.copy())
        result = execute("release")
        if (
            result.get("revision") != revision
            or result.get("source_digest") != context["candidate_digest"]
            or result.get("ready") is not True
        ):
            raise ConnectionFailure("The server did not confirm the verified release revision.")
        url = config["public_url"]
        if url:
            progress.check()
            try:
                opener = urllib.request.build_opener(NoRedirect, urllib.request.ProxyHandler({}))
                with opener.open(url + "/_devloop/health", timeout=8) as response:
                    health = json.loads(response.read(2048))
                with opener.open(url + "/", timeout=8) as response:
                    content = response.read(4_000_001).decode()
                if (
                    health.get("revision") != revision
                    or health.get("source_digest") != context["candidate_digest"]
                    or health.get("ready") is not True
                    or content != context["candidate"]["index.html"]
                ):
                    raise ValueError("Public revision mismatch")
            except (OSError, ValueError):
                raise ConnectionFailure(
                    "The local release is ready, but its public HTTPS revision is unverified. "
                    "Check DNS and the selected reverse-proxy route, then reconcile."
                ) from None
        return {**result, "url": url, "https_verified": bool(url)}
