"""Read-only adapters for DeepSeek Harness and WorkBuddy Desktop."""
from __future__ import annotations

from collections.abc import Iterator
import io
import os
from pathlib import Path
import re
import sqlite3

from .common import Record, _objects, _open, allowed, edges, lines, readonly, unchanged


_DSH_NAME = re.compile(r"session(?:\.v([1-9][0-9]{0,5}))?\.jsonl(?:\.zstd|\.zst)?")
_QUERY = re.compile(r"<user_query>(.*?)</user_query>", re.S)
_REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
_MAGIC = b"\x28\xb5\x2f\xfd"
_WINDOW = 128 * 1024


def _string(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _absolute(value: object) -> str:
    value = _string(value)
    return value if value and "\0" not in value and Path(value).is_absolute() else ""


def _children(folder: Path) -> Iterator[Path]:
    if not folder.is_symlink() and folder.is_dir():
        for child in folder.iterdir():
            if not child.is_symlink():
                yield child


def _compressed_edges(path: Path) -> Iterator[dict]:
    """DSH flushes complete JSONL batches as separate Zstandard frames."""
    try:
        import zstandard as zstd
    except ImportError as exc:
        raise RuntimeError("缺少 zstandard，无法读取压缩日志") from exc

    def frames(blob: bytes, reverse: bool) -> bytes:
        # On a reverse seek require checksummed frames contiguous with EOF.
        # Ambiguous boundaries, unknown schemas or truncated writes lose a
        # title rather than causing an unbounded scan or accepting fragments.
        batches = []
        left, right = 0, len(blob)
        budget = 256 * 1024
        while left < right and budget and len(batches) < 128:
            if reverse:
                left = blob.rfind(_MAGIC, 0, right)
                if left < 0:
                    break
            else:
                boundary = blob.find(_MAGIC, left + 4)
                right = boundary if boundary >= 0 else len(blob)
            frame = blob[left:right]
            try:
                params = zstd.get_frame_parameters(frame)
                if reverse and not params.has_checksum:
                    break
                if (
                    params.content_size not in (zstd.CONTENTSIZE_UNKNOWN, 0)
                    and params.content_size > budget
                ):
                    break
                batch = zstd.ZstdDecompressor(max_window_size=134217728).decompress(
                    frame, max_output_size=budget, allow_extra_data=False
                )
            except zstd.ZstdError:
                break
            if not batch.endswith(b"\n"):
                break
            batches.append(batch)
            budget -= len(batch)
            if reverse:
                left, right = 0, left
            else:
                left, right = right, len(blob)
        return b"".join(reversed(batches) if reverse else batches)

    with _open(path) as f:
        size = os.fstat(f.fileno()).st_size
        start = f.read(_WINDOW)
        head = frames(start, False)
        if not head:
            return
        yield from _objects(io.BytesIO(head))
        if size > _WINDOW:
            f.seek(-_WINDOW, os.SEEK_END)
            start = f.read(_WINDOW)
        tail = frames(start, True)
        if tail and not head.endswith(tail):
            yield from _objects(io.BytesIO(tail))


def _dsh_records(root: Path) -> Iterator[Record]:
    # Generations coexist after a migration. Pick one per directory, by number
    # (not mtime or lexical order), before touching a compressed stream.
    for project in _children(root / "sessions"):
        for session in _children(project):
            versions = []
            for path in _children(session):
                match = _DSH_NAME.fullmatch(path.name)
                if match and allowed(path):
                    versions.append((int(match[1] or 0), path))
            if not versions:
                continue
            _, path = max(versions)
            previous = unchanged(path)
            if previous is not None:
                yield previous
                continue
            compressed = path.suffix in (".zst", ".zstd")
            stream = _compressed_edges(path) if compressed else edges(path)
            try:
                header = next(stream, {})
                sid = _string(header.get("id"))
                if header.get("type") != "session" or not sid:
                    continue
                if header.get("origin") == "subagent" or header.get("parentSession"):
                    yield Record(path, sid, disabled=True)
                    continue
                # The native title is a distinct event. Never manufacture a
                # title from a user turn or keep DSH's verbatim prompt prefix.
                title = ""
                for event in stream:
                    data = event.get("data")
                    if event.get("type") != "session/title" or not isinstance(data, dict):
                        continue
                    source = data.get("source")
                    if isinstance(source, dict) and source.get("kind") == "fallback":
                        continue
                    title = _string(data.get("title"))
                record = Record(path, sid, title, _absolute(header.get("cwd")))
            except (OSError, ValueError):
                # Leave a torn or inaccessible generation out, not its older sibling.
                continue
            finally:
                stream.close()
            yield record


def _workbuddy_records(root: Path) -> Iterator[Record]:
    # Only sessions eligible in the native catalogue are discoverable. A
    # transcript can remain when its session was deleted or the user changed.
    db = root / "workbuddy.db"
    if not db.is_file() or db.is_symlink():
        return
    try:
        with readonly(db) as con:
            fields = {row[1] for row in con.execute("PRAGMA table_info(sessions)")}
            required = {"id", "cwd", "user_id", "deleted_at"}
            if not required <= fields:
                return
            account = os.getenv("MEMBRIDGE_WORKBUDDY_USER_ID", "").strip()
            if not account:
                owners = con.execute("SELECT DISTINCT user_id FROM sessions LIMIT 2").fetchall()
                if len(owners) != 1 or not _string(owners[0][0]):
                    return
                account = owners[0][0]
            columns = ["id", "cwd"] + [c for c in ("custom_title", "title") if c in fields]
            query = (
                "SELECT "
                + ", ".join(columns)
                + " FROM sessions WHERE deleted_at IS NULL AND user_id = ?"
            )
            if "parent_session_id" in fields:
                query += " AND (parent_session_id IS NULL OR parent_session_id = '')"
            metadata = {row["id"]: dict(row) for row in con.execute(query, (account,))}
    except sqlite3.Error:
        # Never fall back to orphaned transcripts on an unreadable catalogue.
        return
    for folder in _children(root / "projects"):
        for path in _children(folder):
            if path.suffix != ".jsonl" or not allowed(path):
                continue
            item = metadata.get(path.stem)
            if item:
                title = _string(item.get("custom_title")) or _string(item.get("title"))
                yield Record(path, path.stem, title, _absolute(item["cwd"]))


def records(kind: str, root: Path) -> Iterator[Record]:
    if kind == "dsh":
        yield from _dsh_records(root)
    elif kind == "workbuddy":
        yield from _workbuddy_records(root)
    else:
        raise ValueError("unknown domestic provider")


def _text(content: object, block_type: str) -> str:
    if not isinstance(content, list):
        return ""
    return "\n".join(
        _string(part.get("text"))
        for part in content
        if isinstance(part, dict) and part.get("type") == block_type
    ).strip()


def messages(kind: str, path: Path) -> Iterator[tuple[str, str]]:
    for event in lines(path):
        if kind == "dsh":
            tag = event.get("type")
            data = event.get("data")
            if tag not in ("user/message", "assistant/message") or not isinstance(data, dict):
                continue
            msg = data.get("message", data)
            if not isinstance(msg, dict):
                continue
            role = tag.split("/")[0]
            if msg.get("role", role) != role:
                continue
            source = msg.get("source")
            if role == "user" and (not isinstance(source, dict) or source.get("kind") != "user"):
                continue
            text = _text(msg.get("content"), "text")
        elif kind == "workbuddy":
            role = event.get("role")
            if event.get("type") != "message" or role not in ("user", "assistant"):
                continue
            if event.get("sessionId", path.stem) != path.stem:
                continue
            text = _text(event.get("content"), "input_text" if role == "user" else "output_text")
            if role == "user":
                text = _REMINDER.sub("", text)
                query = _QUERY.search(text)
                if query:
                    text = query[1]
                elif any(
                    tag in text for tag in ("<user_query>", "<system-reminder>", "<user-context>")
                ):
                    continue
        else:
            raise ValueError("unknown domestic provider")
        if text.strip():
            yield role, text.strip()
