"""Cross-platform advisory locks; OS releases them on interruption or crash."""
import hashlib
import os
from uuid import uuid4
from pathlib import Path
from contextlib import contextmanager

class LockError(RuntimeError):
    pass

def quarantine_checkpoint(path):
    """Preserve an invalid checkpoint while freeing its active name."""
    archive=path.with_name(path.name+".invalid-"+uuid4().hex[:12])
    path.rename(archive)
    return archive

@contextmanager
def exclusive(key):
    directory = Path.home() / ".cache" / "tutorial-cli" / "locks"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (hashlib.sha256(str(key).encode("utf-8")).hexdigest() + ".lock")
    with path.open("a+b") as f:
        if f.tell() == 0:
            f.write(b"\0")
            f.flush()
        f.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise LockError("Another process is already working on this request or file.") from exc
        try:
            yield
        finally:
            f.seek(0)
            if os.name == "nt":
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
