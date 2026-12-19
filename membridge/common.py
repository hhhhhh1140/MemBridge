"""Shared, bounded file readers. No model, network or background worker."""
from __future__ import annotations

import contextlib
import io
import json
import os
import sqlite3
import stat
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Record:
    path: Path
    sid: str
    title: str = ""
    project: str = ""
    disabled: bool = False


_cache = ContextVar("cache", default={})
_scope = ContextVar("root", default=None)
MAX_LINE = 4 * 1024 * 1024
EDGE = 65536


@contextlib.contextmanager
def scanning(root, cache):
    a = _cache.set(cache)
    b = _scope.set(root)
    try:
        yield
    finally:
        _scope.reset(b)
        _cache.reset(a)


def allowed(path: Path) -> bool:
    """Adapters must only read ordinary files inside their configured root."""
    try:
        root = _scope.get()
        return (
            not path.is_symlink()
            and path.is_file()
            and (
                root is None
                or (path.resolve(strict=True) == path.absolute() and path.is_relative_to(root))
            )
        )
    except (OSError, RuntimeError):
        return False


def unchanged(path: Path) -> Record | None:
    hit = _cache.get().get(str(path))
    if hit:
        try:
            st = path.stat()
            if (st.st_mtime_ns, st.st_size, st.st_ino) == hit[:3]:
                return hit[3]
        except OSError:
            pass
    return None


@contextlib.contextmanager
def _open(path):
    if not allowed(path):
        raise FileNotFoundError("Not an allowed regular file")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("Not a regular file")
        yield f


@contextlib.contextmanager
def readonly(db: Path):
    if not allowed(db):
        raise sqlite3.OperationalError("Metadata database unavailable")
    # Probe before yielding: SQLite may defer opening the WAL until first read.
    conn = None
    try:
        try:
            conn = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=0.25)
            conn.execute("SELECT name FROM sqlite_master LIMIT 1").fetchone()
        except sqlite3.OperationalError as exc:
            if conn is not None:
                conn.close()
            if "unable to open database file" not in str(exc):
                raise
            # No live transactions may be ignored. Only use a read-only main
            # file when checkpoints are complete and no journal has data.
            for suffix in ("-wal", "-journal"):
                other = Path(str(db) + suffix)
                try:
                    if other.stat().st_size:
                        raise exc
                except FileNotFoundError:
                    pass
            conn = sqlite3.connect(db.as_uri() + "?mode=ro&immutable=1", uri=True)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        conn.execute("PRAGMA trusted_schema=OFF")
        yield conn
    finally:
        if conn is not None:
            conn.close()


def _objects(f):
    while True:
        line = f.readline(MAX_LINE + 1)
        if not line:
            return
        if len(line) > MAX_LINE:
            while line and not line.endswith(b"\n"):
                line = f.readline(65536)
            continue
        try:
            obj = json.loads(line)
        except (ValueError, UnicodeError, RecursionError):
            continue  # incomplete last lines are retried at next sync
        if isinstance(obj, dict):
            yield obj


def lines(path: Path):
    try:
        with _open(path) as f:
            if path.suffix in (".zst", ".zstd"):
                try:
                    import zstandard
                except ImportError as exc:
                    raise RuntimeError("缺少 zstandard，无法读取压缩日志") from exc
                try:
                    with zstandard.ZstdDecompressor(max_window_size=134217728).stream_reader(
                        f, read_across_frames=True, closefd=False
                    ) as dec:
                        with io.BufferedReader(dec) as buf:
                            yield from _objects(buf)
                except zstandard.ZstdError as exc:
                    raise ValueError("无效的 zstd 压缩日志") from exc
            else:
                yield from _objects(f)
    except FileNotFoundError:
        return


def edges(path: Path):
    """Read at most 128 KiB for metadata, skip split records at cut points."""
    try:
        with _open(path) as f:
            size = os.fstat(f.fileno()).st_size
            if size <= 2 * EDGE:
                yield from _objects(io.BytesIO(f.read(2 * EDGE)))
                return
            head = f.read(EDGE)
            yield from _objects(io.BytesIO(head[: head.rfind(b"\n") + 1]))
            f.seek(-EDGE, os.SEEK_END)
            tail = f.read(EDGE)
            if b"\n" in tail:
                yield from _objects(io.BytesIO(tail.split(b"\n", 1)[1]))
    except OSError:
        return


def small_json(path: Path) -> dict:
    try:
        with _open(path) as f:
            raw = f.read(2097153)
            if len(raw) <= 2097152:
                data = json.loads(raw)
                if isinstance(data, dict):
                    return data
    except (OSError, ValueError, RecursionError):
        pass
    return {}
