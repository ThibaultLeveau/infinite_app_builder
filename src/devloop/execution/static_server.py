"""Fixed trusted static server installed by the SSH recipe. Never imports target code."""

import json
import mimetypes
import os
import socketserver
import stat
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit


class UnixHTTPServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    # HTTP/2 proxies open many upstream connections together for CSS/module graphs.
    # The UnixStreamServer default (5) rejects nonblocking dials during that burst.
    request_queue_size = 128


def serve(root, port, proxy_socket=""):
    root = Path(root)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            try:
                release = (root / "current").resolve(strict=True)
                if release.parent != (root / "releases").resolve(strict=True):
                    raise ValueError("Invalid release")
                name = unquote(urlsplit(self.path).path)
                if name == "/_devloop/health":
                    body = (release / "_devloop-release.json").read_bytes()
                    kind = "application/json"
                else:
                    path = release / ("index.html" if name == "/" else name.lstrip("/"))
                    if (
                        not path.resolve(strict=True).is_relative_to(release)
                        or any(
                            p.startswith((".", "_devloop")) for p in path.relative_to(release).parts
                        )
                        or not path.is_file()
                        or path.is_symlink()
                    ):
                        raise ValueError("Invalid file")
                    body = path.read_bytes()
                    kind = mimetypes.guess_type(str(path))[0] or "text/plain"
                    if path.suffix == ".mjs":
                        kind = "text/javascript"
                self.send_response(200)
                self.send_header("Content-Type", kind + "; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)
            except (OSError, ValueError):
                self.send_error(404)

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    if proxy_socket:
        socket = Path(proxy_socket)
        if socket.exists():
            if not stat.S_ISSOCK(socket.lstat().st_mode):
                raise ValueError("Refusing to replace a non-socket")
            socket.unlink()

        unix = UnixHTTPServer(proxy_socket, Handler)
        os.chmod(proxy_socket, 0o666)
        threading.Thread(target=unix.serve_forever, daemon=True).start()
    server.serve_forever()


if __name__ == "__main__":
    # One trusted JSON config; no shell expansion or target-selected command.
    config = json.loads(Path(sys.argv[1]).read_text())
    serve(config["root"], config["port"], config["proxy_socket"])
