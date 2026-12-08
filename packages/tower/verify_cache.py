"""Atomic local connection-check cache; never executes or retries a check.

The process lock coordinates CLI instances and the server after it imports this
module. Old server processes must be restarted separately when their jobs allow.
"""
from contextlib import contextmanager
from datetime import datetime
import errno
import json
import os
from pathlib import Path
import tempfile
import threading
import time


_thread_lock = threading.Lock()


class CacheFormatError(ValueError):
    pass


def _sharing_error(error):
    code = getattr(error, "winerror", None)
    return os.name == "nt" and (code in (5, 32, 33) or (code is None and error.errno == errno.EACCES))


def _read(path):
    deadline = time.monotonic() + 0.5
    while True:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            break
        except FileNotFoundError:
            return {}
        except (ValueError, UnicodeError) as error:
            raise CacheFormatError(f"Invalid verification cache: {path}") from error
        except OSError as error:
            remaining = deadline - time.monotonic()
            if not _sharing_error(error) or remaining <= 0:
                raise
            time.sleep(min(0.01, remaining))
    if not isinstance(data, dict):
        raise CacheFormatError(f"Verification cache must be an object: {path}")
    return data


def load(path):
    """Display reads retain the empty-cache fallback."""
    try:
        return _read(Path(path))
    except (OSError, ValueError):
        return {}


@contextmanager
def _writer_lock(path, timeout):
    deadline = time.monotonic() + timeout
    if not _thread_lock.acquire(timeout=timeout):
        raise TimeoutError("Verification cache writer is busy")
    try:
        lock_path = path.with_suffix(path.suffix + ".lock")
        with open(lock_path, "a+b") as stream:
            if os.fstat(stream.fileno()).st_size == 0:
                stream.write(b"\0")
                stream.flush()
            locked = False
            try:
                while True:
                    stream.seek(0)
                    try:
                        if os.name == "nt":
                            import msvcrt

                            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                        else:
                            import fcntl

                            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                        locked = True
                        break
                    except OSError as error:
                        if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                            raise
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise TimeoutError("Verification cache writer is busy") from error
                        time.sleep(min(0.025, remaining))
                yield
            finally:
                if locked:
                    stream.seek(0)
                    if os.name == "nt":
                        import msvcrt

                        msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl

                        fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
    finally:
        _thread_lock.release()


def _timestamp(value):
    if not isinstance(value, dict):
        return None
    try:
        stamp = datetime.fromisoformat(value["ts"])
        return stamp if stamp.utcoffset() is not None else None
    except (KeyError, TypeError, ValueError):
        return None


def _publish(path, payload, timeout):
    descriptor, name = tempfile.mkstemp(prefix="." + path.stem + ".", suffix=".tmp", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        deadline = time.monotonic() + timeout
        while True:
            try:
                os.replace(temporary, path)
                return
            except OSError as error:
                if not _sharing_error(error):
                    raise
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise
                time.sleep(min(0.025, remaining))
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def merge(path, updates, *, removals=None, lock_timeout=8.0, replace_timeout=2.0):
    """Merge computed IDs under a process lock, then atomically publish."""
    path = Path(path)
    if not isinstance(updates, dict) or any(
        not isinstance(k, str) or not isinstance(v, dict) for k, v in updates.items()
    ):
        raise TypeError("Verification updates must map program IDs to result objects")
    updates = json.loads(json.dumps(updates, ensure_ascii=False, allow_nan=False))
    path.parent.mkdir(parents=True, exist_ok=True)
    with _writer_lock(path, lock_timeout):
        current = _read(path)
        for key, old in (removals or {}).items():
            if key not in updates and key in current and current[key] == old:
                del current[key]
        for key, value in updates.items():
            old_stamp, new_stamp = _timestamp(current.get(key)), _timestamp(value)
            if old_stamp is None or new_stamp is None or new_stamp >= old_stamp:
                current[key] = value
        payload = json.dumps(current, ensure_ascii=False, indent=1, allow_nan=False).encode("utf-8")
        _publish(path, payload, replace_timeout)
        return current
