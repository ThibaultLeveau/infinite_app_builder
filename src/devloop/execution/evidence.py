"""Bounded inline visual evidence. Never fetch URLs or decode pixels on the host."""

import base64
import hashlib
import json
import re
import struct

MAX_IMAGES = 12
MAX_IMAGE_BYTES = 128 * 1024
MAX_TOTAL_BYTES = 512 * 1024


def dimensions(data, kind):
    if kind == "png" and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        return struct.unpack(">II", data[16:24])
    if kind == "jpeg" and data[:2] == b"\xff\xd8" and data[-2:] == b"\xff\xd9":
        offset = 2
        while offset + 4 <= len(data):
            if data[offset] != 255:
                break
            marker = data[offset + 1]
            if marker == 255:
                offset += 1
                continue
            length = int.from_bytes(data[offset + 2 : offset + 4], "big")
            if length < 2 or offset + 2 + length > len(data):
                break
            if marker in (0xC0, 0xC1, 0xC2) and length >= 8:
                height, width = struct.unpack(">HH", data[offset + 5 : offset + 9])
                return width, height
            offset += 2 + length
    raise ValueError("Invalid PNG/JPEG evidence header")


def validate_images(values):
    if not isinstance(values, list) or len(values) > MAX_IMAGES:
        raise ValueError("Visual evidence exceeds 12 images")
    images, total = [], 0
    for value in values:
        if not isinstance(value, dict):
            raise ValueError("Invalid image evidence")
        name, url = value.get("capture"), value.get("image")
        if (
            not isinstance(name, str)
            or not name.strip()
            or not re.fullmatch(r"[^\x00-\x1f\x7f]{1,100}", name)
        ):
            raise ValueError("Invalid capture name")
        if not isinstance(url, str) or len(url) > MAX_IMAGE_BYTES * 4 // 3 + 30:
            raise ValueError("Image exceeds 128 KiB")
        match = re.fullmatch(r"data:image/(png|jpeg);base64,([A-Za-z0-9+/=]+)", url)
        if not match:
            raise ValueError("Only inline PNG/JPEG evidence is allowed")
        data = base64.b64decode(match[2], validate=True)
        if len(data) > MAX_IMAGE_BYTES:
            raise ValueError("Image exceeds 128 KiB")
        try:
            width, height = dimensions(data, match[1])
        except struct.error:
            raise ValueError("Truncated image header") from None
        if not (1 <= width <= 2048 and 1 <= height <= 2048 and width * height <= 3_000_000):
            raise ValueError("Image dimensions exceed the evidence limit")
        total += len(data)
        if total > MAX_TOTAL_BYTES:
            raise ValueError("Visual evidence exceeds 512 KiB")
        images.append(
            {
                "capture": name,
                "image": url,
                "width": width,
                "height": height,
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        )
    return images


def image_metadata(values):
    return [{key: value for key, value in item.items() if key != "image"} for item in values]


def bounded_output(output):
    if len(output) <= 6000:
        return output
    marker = "\n[Middle of output omitted]\n"
    return output[:3000] + marker + output[-(3000 - len(marker)) :]


def tap_failures(output):
    """Keep bounded failing TAP blocks before head/tail log reduction.

    Diagnostics never determine a passing verdict. Incomplete or invalid capture
    payloads must not leak into text, including on timeout.
    """
    lines = [
        "# Capture payload omitted."
        if '"image"' in line
        else (line if len(line) <= 1000 else line[:970] + " [Line details omitted]")
        for line in output.splitlines()
    ]
    starts = [i for i, line in enumerate(lines) if re.match(r"\s*not ok\b", line)]
    failures = []
    for start in starts[:20]:
        end = start + 1
        while end < len(lines) and not re.match(
            r"\s*(?:(?:not )?ok\b|# (?:Subtest:|tests |pass |fail )|1\.\.)", lines[end]
        ):
            end += 1
            if lines[end - 1].strip() == "...":
                break  # Do not attach diagnostics from subsequent unrelated tests.
        block = "\n".join(lines[start:end]).strip()
        if len(block) > 2400:
            block = block[:1800] + "\n[Failure details omitted]\n" + block[-550:]
        failures.append(block)
    return {"failures": failures, "failures_omitted": max(0, len(starts) - 20)}


def tap_evidence(output):
    """Extract declared captures before truncating text, preserving failure diagnostics."""
    lines, images = [], []
    for line in output.splitlines():
        text = line.lstrip().removeprefix("# ")
        if text.startswith("{") and '"image"' in text:
            if len(text) > MAX_IMAGE_BYTES * 4 // 3 + 1024:
                raise ValueError("Image diagnostic exceeds its bound")
            value = json.loads(text)
            images.append(value)
            if len(images) > MAX_IMAGES:
                raise ValueError("Too many image diagnostics")
            lines.append("# Visual capture: " + str(value.get("capture", ""))[:100])
        else:
            lines.append(line[:1000])
    return bounded_output("\n".join(lines)), validate_images(images)
