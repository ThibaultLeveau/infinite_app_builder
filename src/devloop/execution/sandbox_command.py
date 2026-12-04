"""Trusted command wrapper inside the sandbox. Never imported on the host."""

import json
import os
import selectors
import subprocess
import sys


def main():
    data = json.loads(sys.stdin.buffer.read(1_000_001))
    command = data.get("command")
    if not isinstance(command, str) or not command.strip() or len(command.encode()) > 1_000_000:
        raise ValueError("Supply a nonempty command below 1 MB")
    process = subprocess.Popen(
        ["/bin/bash", "-c", command],
        cwd="/work",
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    output, omitted = bytearray(), False
    os.set_blocking(process.stdout.fileno(), False)

    def retain(chunk):
        nonlocal omitted
        output.extend(chunk)
        if len(output) > 65536:
            del output[: len(output) - 65536]
            omitted = True

    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ)
        while selector.get_map():
            for key, _ in selector.select(0.25):
                chunk = os.read(key.fileobj.fileno(), 65536)
                if not chunk:
                    selector.unregister(key.fileobj)
                    break
                retain(chunk)
            # A background server may inherit stdout. Shell completion must still return.
            if process.poll() is not None:
                # Drain the exited command's buffered tail without waiting for a
                # background server that inherited its stdout to close the pipe.
                for _ in range(16):
                    try:
                        chunk = os.read(process.stdout.fileno(), 65536)
                    except BlockingIOError:
                        break
                    if not chunk:
                        break
                    retain(chunk)
                break
    code = process.wait()
    return {
        "success": code == 0,
        "exit_code": code,
        "text": ("[Earlier output omitted]\n" if omitted else "")
        + output.decode("utf-8", errors="replace"),
    }


if __name__ == "__main__":
    try:
        print(json.dumps(main()))
    except Exception as error:
        print(json.dumps({"success": False, "text": str(error)[:1000]}))
        sys.exit(1)
