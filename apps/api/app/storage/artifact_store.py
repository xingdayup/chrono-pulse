"""Content-addressed local artifact store with strict SHA-256 path validation."""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_EXT_RE = re.compile(r"^[a-z0-9]{1,10}$")


@dataclass(frozen=True, slots=True)
class ArtifactRef:
    sha256: str
    ext: str
    size_bytes: int


class ArtifactStore:
    """Stores raw source snapshots and cropped figures under a root directory by SHA-256."""

    def __init__(self, root_dir: Path) -> None:
        self._root = root_dir.resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    @property
    def root(self) -> Path:
        return self._root

    def _validate_sha(self, sha256: str) -> str:
        normalized = sha256.strip().lower()
        if not _SHA256_RE.match(normalized):
            raise ValueError(f"Invalid artifact SHA-256: {sha256!r}")
        return normalized

    def _normalize_ext(self, ext: str) -> str:
        cleaned = ext.strip().lower().lstrip(".")
        if not _EXT_RE.match(cleaned):
            raise ValueError(f"Invalid artifact extension: {ext!r}")
        return cleaned

    def put(self, data: bytes, ext: str) -> ArtifactRef:
        clean_ext = self._normalize_ext(ext)
        digest = hashlib.sha256(data).hexdigest()
        subdir = self._root / digest[:2]
        subdir.mkdir(parents=True, exist_ok=True)
        target = (subdir / f"{digest}.{clean_ext}").resolve()
        if not target.is_relative_to(self._root):
            raise ValueError("Resolved artifact path escapes root directory.")

        if not target.exists():
            fd, tmp_name = tempfile.mkstemp(dir=subdir, prefix=f".{digest}.", suffix=".tmp")
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(data)
                os.replace(tmp_name, target)
            except BaseException:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise

        return ArtifactRef(sha256=digest, ext=clean_ext, size_bytes=len(data))

    def path_of(self, sha256: str, ext: str | None = None) -> Path:
        digest = self._validate_sha(sha256)
        subdir = self._root / digest[:2]
        if ext is not None:
            clean_ext = self._normalize_ext(ext)
            candidate = (subdir / f"{digest}.{clean_ext}").resolve()
            if not candidate.is_relative_to(self._root) or not candidate.is_file():
                raise FileNotFoundError(f"Artifact not found: {digest}.{clean_ext}")
            return candidate

        if not subdir.is_dir():
            raise FileNotFoundError(f"Artifact not found: {digest}")
        matches = sorted(subdir.glob(f"{digest}.*"))
        for match in matches:
            resolved = match.resolve()
            if resolved.is_relative_to(self._root) and resolved.is_file():
                return resolved
        raise FileNotFoundError(f"Artifact not found: {digest}")

    def read_bytes(self, sha256: str, ext: str | None = None) -> bytes:
        return self.path_of(sha256, ext=ext).read_bytes()
