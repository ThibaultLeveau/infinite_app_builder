"""Private provider volume and a public-key encrypted, short-lived callback mailbox."""

import base64
import json
import os
import re
import stat
import tempfile
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa


def oaep():
    return padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None)


def seal(public_key: str, values: dict) -> str:
    key = serialization.load_pem_public_key(public_key.encode())
    return base64.b64encode(key.encrypt(json.dumps(values).encode(), oaep())).decode()


class PrivateStore:
    def __init__(self, root: Path):
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if root.is_symlink() or root.stat().st_uid != os.getuid():
            raise ValueError("The credential directory must be owned by the service")
        root.chmod(0o700)
        self.root = root
        self._mailbox_cache = None

    def path(self, name):
        if not re.fullmatch(r"[a-z][a-z0-9_.-]{0,63}", name):
            raise ValueError("Invalid credential name")
        return self.root / name

    def read(self, name):
        path = self.path(name)
        if not path.exists():
            return None
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
                raise ValueError("Credential permissions are unsafe")
            return stream.read(1024 * 1024)

    def write(self, name, value: bytes):
        fd, temporary = tempfile.mkstemp(prefix=".pending-", dir=self.root)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(value)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path(name))
            directory = os.open(self.root, os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            Path(temporary).unlink(missing_ok=True)

    def load(self, name):
        data = self.read(name)
        return json.loads(data) if data else None

    def save(self, name, data):
        self.write(name, json.dumps(data).encode())

    def delete(self, name):
        self.path(name).unlink(missing_ok=True)

    def mailbox_key(self):
        data = self.read("mailbox.pem")
        if data is None:
            key = rsa.generate_private_key(public_exponent=65537, key_size=4096)
            data = key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
            self.write("mailbox.pem", data)
        # Reread through the permission/symlink guard on every access. Validating
        # an unchanged 4096-bit RSA key on each heartbeat consumes substantial
        # CPU even while projects are stopped. Changed bytes require validation.
        cached = self._mailbox_cache
        if cached is not None and cached[0] == data:
            return cached[1]
        key = serialization.load_pem_private_key(data, password=None)
        self._mailbox_cache = (data, key)
        return key

    def public_key(self):
        return (
            self.mailbox_key()
            .public_key()
            .public_bytes(
                serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
            )
            .decode()
        )

    def unseal(self, value):
        return json.loads(self.mailbox_key().decrypt(base64.b64decode(value), oaep()))
