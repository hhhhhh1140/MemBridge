"""Local file adapters. Discovery never promotes a prompt or preview to a title."""
from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .common import Record, allowed, edges, lines, readonly, small_json, unchanged


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _absolute(value: object) -> str:
    return (
        value if isinstance(value, str) and "\x00" not in value and Path(value).is_absolute() else ""
    )


def _metadata(db: Path, table: str, fields: str) -> dict[str, dict]:
    """Table and field names are constants here. Never SELECT bodies or previews."""
    if not allowed(db):
        return {}
    try:
        with readonly(db) as con:
            available = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
            names = fields.split()
            if names[0] not in available:
                return {}
            if table == "threads" and "name" in available:
                # Recent Codex builds may put prompt text in the legacy column.
                names.remove("title")
            columns = ", ".join(n for n in names if n in available)
            rows = con.execute(f"SELECT {columns} FROM {table}")
            return {r[0]: dict(r) for r in rows}
    except (sqlite3.Error, OSError, UnicodeError):
        return {}


_UUID = re.compile(r"([0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12})$")


def _codex(root: Path) -> Iterator[Record]:
    names = {}
    index = root / "session_index.jsonl"
    if allowed(index):
        for entry in lines(index):
            sid = _text(entry.get("id"))
            if sid and isinstance(entry.get("thread_name"), str):
                names[sid] = _text(entry["thread_name"])
    threads = {}
    versions = [db for db in root.glob("state_*.sqlite") if db.stem[6:].isdigit()]
    if versions:
        db = max(versions, key=lambda p: (len(p.name), p.name))
        threads = _metadata(
            db,
            "threads",
            "id name title cwd rollout_path archived agent_role attached_thread_parent_id",
        )
    by_path = {r["rollout_path"]: sid for sid, r in threads.items() if _text(r.get("rollout_path"))}
    for path in (root / "sessions").glob("*/*/*/*.jsonl"):
        if not allowed(path):
            continue
        match = _UUID.search(path.stem)
        sid = by_path.get(str(path)) or (match[1] if match else path.stem)
        row = threads.get(sid, {})
        project = _absolute(row.get("cwd"))
        child = False
        if not project:
            cached = unchanged(path)
            if cached:
                sid, project, child = cached.sid, cached.project, cached.disabled
            else:
                for obj in edges(path):
                    meta = obj.get("payload")
                    if obj.get("type") != "session_meta" or not isinstance(meta, dict):
                        continue
                    sid = _text(meta.get("id")) or sid
                    project = _absolute(meta.get("cwd"))
                    src = meta.get("source")
                    child = bool(
                        meta.get("agent_role") or (isinstance(src, dict) and "subagent" in src)
                    )
                    break
            row = threads.get(sid, {})
        disabled = bool(
            child
            or row.get("archived")
            or row.get("agent_role")
            or row.get("attached_thread_parent_id")
        )
        title = names.get(sid) or _text(row.get("name")) or _text(row.get("title"))
        yield Record(path, sid, title, project, disabled)


def _claude(root: Path) -> Iterator[Record]:
    for folder in (root / "projects").glob("*"):
        if folder.is_symlink() or not folder.is_dir() or (root / "projects").is_symlink():
            continue
        idx = folder / "sessions-index.json"
        entries = small_json(idx).get("entries") if allowed(idx) else None
        by_id = (
            {_text(r.get("sessionId")): r for r in entries if isinstance(r, dict)}
            if isinstance(entries, list)
            else {}
        )
        for path in folder.glob("*.jsonl"):
            if not allowed(path):
                continue
            info = by_id.get(path.stem, {})
            cached = unchanged(path)
            if cached and not info:
                yield cached
                continue
            project = _absolute(info.get("projectPath"))
            custom, auto = _text(info.get("customTitle")), _text(info.get("aiTitle"))
            disabled = bool(info.get("isSidechain") or path.stem.startswith("agent-"))
            for obj in edges(path):
                cwd = _absolute(obj.get("cwd"))
                # Do not infer a project by decoding the lossy directory slug.
                disabled |= bool(obj.get("isSidechain") or (cwd and project and cwd != project))
                project = project or cwd
                custom = _text(obj.get("customTitle")) or custom
                auto = _text(obj.get("aiTitle")) or auto
            yield Record(path, path.stem, custom or auto, project, disabled)


def _workspace(raw: object) -> tuple[str, bool]:
    if not raw:
        return "", False
    try:
        workspaces = raw if isinstance(raw, list) else json.loads(raw)
        if not isinstance(workspaces, list) or len(workspaces) != 1:
            return "", bool(workspaces)
        uri = urlsplit(_text(workspaces[0]))
        if uri.scheme != "file" or uri.netloc not in ("", "localhost") or uri.query or uri.fragment:
            return "", True
        path = _absolute(unquote(uri.path, errors="strict"))
        return path, not path
    except (TypeError, ValueError, RecursionError):
        return "", True


def _antigravity(root: Path) -> Iterator[Record]:
    summaries = _metadata(
        root / "conversation_summaries.db",
        "conversation_summaries",
        "conversation_id title workspace_uris parent_conversation_id archived",
    )
    # Some CLI builds only link a transcript to a workspace via the metadata cache.
    fallback = small_json(root / "cache/conversation_metadata.json").get("conversations")
    for folder in (root / "brain").glob("*/.system_generated/logs"):
        sid = folder.parents[1].name
        path = folder / "transcript.jsonl"
        if not allowed(path):
            path = folder / "transcript_full.jsonl"
            if not allowed(path):
                continue
        row = summaries.get(sid, {})
        if not row and isinstance(fallback, dict):
            info = fallback.get(sid)
            summary = info.get("summary") if isinstance(info, dict) else None
            if isinstance(summary, dict) and summary.get("ID", sid) == sid:
                row = {
                    "title": summary.get("Title"),
                    "workspace_uris": summary.get("WorkspaceURIs"),
                    "parent_conversation_id": info.get("is_internal")
                    or summary.get("ParentConversationID"),
                }
        project, disabled = _workspace(row.get("workspace_uris"))
        disabled |= bool(row.get("parent_conversation_id") or row.get("archived"))
        yield Record(path, sid, _text(row.get("title")), project, disabled)


def records(kind: str, root: Path) -> Iterator[Record]:
    yield from {"codex": _codex, "claude": _claude, "antigravity": _antigravity}[kind](root)


def _blocks(content: object, types: set[str]) -> str:
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list):
        return ""
    return "\n".join(
        _text(b.get("text")) for b in content if isinstance(b, dict) and _text(b.get("type")) in types
    ).strip()


def _codex_messages(path: Path) -> Iterator[tuple[str, str]]:
    roles = {"user_message": "user", "agent_message": "assistant"}
    found = False
    for obj in lines(path):
        p = obj.get("payload")
        if obj.get("type") != "event_msg" or not isinstance(p, dict):
            continue
        role = roles.get(_text(p.get("type")))
        text = _text(p.get("message"))
        if role and text and p.get("phase") != "commentary":
            found = True
            yield role, text
    # Older rollouts may contain only replay items. Do not count both streams.
    if found:
        return
    for obj in lines(path):
        p = obj.get("payload")
        if obj.get("type") != "response_item" or not isinstance(p, dict) or p.get("type") != "message":
            continue
        role = _text(p.get("role"))
        if role not in ("user", "assistant") or p.get("phase") == "commentary":
            continue
        text = _blocks(p.get("content"), {"input_text" if role == "user" else "output_text"})
        if text and not text.startswith(
            (
                "<environment_context>",
                "<permissions instructions>",
                "# AGENTS.md instructions",
                "<turn_aborted>",
            )
        ):
            yield role, text


def messages(kind: str, path: Path) -> Iterator[tuple[str, str]]:
    if kind == "codex":
        yield from _codex_messages(path)
        return
    for obj in lines(path):
        if kind == "claude":
            msg, role = obj.get("message"), obj.get("type")
            if role not in ("user", "assistant") or not isinstance(msg, dict):
                continue
            if any(obj.get(k) for k in ("isMeta", "isCompactSummary", "isSidechain", "toolUseResult")):
                continue
            if msg.get("role", role) != role:
                continue
            text = _blocks(msg.get("content"), {"text"})
        elif kind == "antigravity":
            pair = (obj.get("source"), obj.get("type"))
            if pair == ("USER_EXPLICIT", "USER_INPUT"):
                role = "user"
            elif pair == ("MODEL", "PLANNER_RESPONSE"):
                role = "assistant"
            else:
                continue
            text = _text(obj.get("content"))
            if role == "user":
                if "<USER_REQUEST>" in text:
                    text = text.partition("<USER_REQUEST>")[2].partition("</USER_REQUEST>")[0]
                text = text.partition("<ADDITIONAL_METADATA>")[0].strip()
        else:
            raise ValueError("Unknown transcript provider")
        if text:
            yield role, text
