"""Content-addressed blob storage. Identical bytes are stored once and never overwritten."""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from pathlib import Path
from typing import BinaryIO

from replicalab.core.config import get_settings
from replicalab.core.errors import NotFound, TooLarge

_DIGEST = re.compile(r"^[0-9a-f]{64}$")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


class Storage:
    def __init__(self, root: Path | None = None) -> None:
        self.root = root or get_settings().storage_dir

    def path(self, digest: str) -> Path:
        if not _DIGEST.match(digest):
            raise NotFound("Artifact not found.")
        return self.root / digest[:2] / digest

    def put_stream(self, source: BinaryIO, max_bytes: int) -> tuple[str, int]:
        self.root.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=self.root, prefix=".upload-")
        h, size = hashlib.sha256(), 0
        try:
            with os.fdopen(fd, "wb") as out:
                while chunk := source.read(1 << 20):
                    size += len(chunk)
                    if size > max_bytes:
                        raise TooLarge(f"The file is larger than {max_bytes // (1 << 20)} MB.")
                    h.update(chunk)
                    out.write(chunk)
            target = self.path(h.hexdigest())
            target.parent.mkdir(exist_ok=True)
            if target.exists():
                os.unlink(name)
            else:
                os.chmod(name, 0o440)
                os.replace(name, target)
        except BaseException:
            Path(name).unlink(missing_ok=True)
            raise
        return h.hexdigest(), size

    def put_bytes(self, data: bytes) -> tuple[str, int]:
        import io

        return self.put_stream(io.BytesIO(data), max(len(data), 1))

    def put_file(self, path: Path, max_bytes: int) -> tuple[str, int]:
        with path.open("rb") as f:
            return self.put_stream(f, max_bytes)

    def read(self, digest: str) -> bytes:
        path = self.path(digest)
        if not path.is_file():
            raise NotFound("The stored file is missing.", code="artifact_missing")
        return path.read_bytes()

    def verify(self, digest: str) -> bool:
        """True when the blob exists and its bytes still hash to its name."""
        path = self.path(digest)
        return path.is_file() and sha256_file(path) == digest

    def delete(self, digest: str) -> None:
        self.path(digest).unlink(missing_ok=True)
