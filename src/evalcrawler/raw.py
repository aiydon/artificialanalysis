from __future__ import annotations

import hashlib
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlparse

from .models import RawRef

_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


class RawArchive:
    """Content-addressed copy of every downloaded source file.

    Files are written once per SHA-256, so repeated crawls only add new bytes.
    """

    def __init__(self, root: Path) -> None:
        self.root = root

    def save(self, source: str, dataset: str, url: str, content: bytes, suffix: str) -> RawRef:
        digest = hashlib.sha256(content).hexdigest()
        basename = unquote(Path(urlparse(url).path).name) or f"download{suffix}"
        basename = _SAFE.sub("_", basename)[:80]
        if not basename.endswith(suffix):
            basename = f"{basename}{suffix}"
        directory = self.root / source
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{digest[:16]}-{basename}"
        if not path.exists():
            handle = tempfile.NamedTemporaryFile(delete=False, dir=directory)
            try:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
                temp_path = Path(handle.name)
            finally:
                handle.close()
            os.replace(temp_path, path)
        return RawRef(
            source=source,
            dataset=dataset,
            url=url,
            sha256=digest,
            path=str(path.relative_to(self.root.parent)),
            size=len(content),
        )
