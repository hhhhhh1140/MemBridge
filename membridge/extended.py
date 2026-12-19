"""Read-only Qwen, Kimi, Pi, legacy OpenClaw, Gemini and CodeBuddy CLI adapters."""
from __future__ import annotations

from collections.abc import Iterator
import hashlib
from pathlib import Path

from .common import Record, edges, lines, small_json, unchanged
from .domestic import messages as buddy_messages


_INTERNAL = (
    "<system>",
    "<system-reminder",
    "<system_reminder>",
    "<local-command-stdout>",
    "<command-name>",
    "<command-message>",
    "<teammate-message>",
)


def _str(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def _project(value) -> str:
    # Trailing whitespace can distinguish two real workspace directories.
    raw = value if isinstance(value, str) else ""
    return raw if Path(raw).is_absolute() and "\0" not in raw else ""


def _files(root: Path, pattern: str) -> Iterator[Path]:
    # Avoid indexing subagent folders or following links outside this store.
    if root.is_symlink() or not root.is_dir():
        return
    head, _, rest = pattern.partition("/")
    for path in root.glob(head):
        if path.is_symlink():
            continue
        if rest:
            yield from _files(path, rest)
        elif path.is_file():
            yield path


def _qwen(path: Path) -> Record:
    sid = project = title = ""
    for row in edges(path):
        sid = sid or _str(row.get("sessionId"))
        project = project or _project(row.get("cwd"))
        if row.get("type") == "system" and row.get("subtype") == "custom_title":
            payload = row.get("systemPayload")
            if isinstance(payload, dict):
                title = _str(payload.get("customTitle"))
    return Record(path, sid or path.stem, title, project)


def _codebuddy(path: Path) -> Record:
    project = custom = generated = ""
    for row in edges(path):
        if row.get("sessionId", path.stem) != path.stem:
            continue
        project = project or _project(row.get("cwd"))
        if row.get("type") == "ai-title":
            generated = _str(row.get("aiTitle"))
        elif row.get("type") == "custom-title":
            custom = _str(row.get("customTitle"))
    return Record(path, path.stem, custom or generated, project)


def _gemini(root: Path) -> Iterator[Record]:
    # A Gemini project short ID can change independently of its transcript.
    registry = small_json(root / "projects.json").get("projects")
    known = {}
    if isinstance(registry, dict):
        for cwd, slug in registry.items():
            if _str(slug):
                known[slug] = _project(cwd) if slug not in known else ""
    for path in _files(root, "tmp/*/chats/session-*.jsonl"):
        project = known.get(path.parent.parent.name, "")
        prior = unchanged(path)
        if prior is not None:
            yield Record(path, prior.sid, prior.title, project)
            continue
        sid = title = ""
        disabled = False
        for row in edges(path):
            meta = row.get("$set", row)
            if not isinstance(meta, dict) or ("sessionId" not in meta and "$set" not in row):
                continue
            sid = sid or _str(meta.get("sessionId"))
            disabled |= meta.get("kind") == "subagent"
            if "summary" in meta:
                title = _str(meta.get("summary"))
        if sid:
            yield Record(path, sid, title, project, disabled)


def _kimi(root: Path) -> Iterator[Record]:
    # The local directory name is an identifier derived by Kimi from the cwd.
    known = {}
    dirs = small_json(root / "kimi.json").get("work_dirs")
    for item in dirs if isinstance(dirs, list) else ():
        cwd = _project(item.get("path")) if isinstance(item, dict) else ""
        if cwd:
            key = hashlib.md5(cwd.encode("utf-8", "replace"), usedforsecurity=False).hexdigest()
            known[key] = cwd
    for path in _files(root, "sessions/*/*/context.jsonl"):
        state = small_json(path.with_name("state.json"))
        name = _str(state.get("custom_title")) or _str(state.get("title"))
        yield Record(
            path,
            path.parent.name,
            name,
            known.get(path.parent.parent.name, ""),
            disabled=state.get("archived") is True,
        )


def _pi(path: Path, catalog: dict | None = None) -> Record:
    sid = project = title = ""
    for row in edges(path):
        if row.get("type") == "session":
            sid = sid or _str(row.get("id"))
            project = project or _project(row.get("cwd"))
        elif row.get("type") == "session_info":
            title = _str(row.get("name"))
    sid = sid or path.stem
    meta = (catalog or {}).get(sid, {})
    title = title or _str(meta.get("label")) or _str(meta.get("displayName"))
    return Record(path, sid, title, project, disabled=bool(meta.get("spawnedBy")))


def records(kind: str, root: Path) -> Iterator[Record]:
    if kind == "kimi":
        yield from _kimi(root)
    elif kind == "gemini":
        yield from _gemini(root)
    elif kind in ("qwen", "pi", "codebuddy"):
        pattern, parse = {
            "qwen": ("projects/*/chats/*.jsonl", _qwen),
            "pi": ("sessions/*/*.jsonl", _pi),
            "codebuddy": ("projects/*/*.jsonl", _codebuddy),
        }[kind]
        for path in _files(root, pattern):
            yield unchanged(path) or parse(path)
    elif kind == "openclaw":
        # Newer installations store live conversations in SQLite. Do not
        # treat a migrated, deleted or compressed archive as a live session.
        catalogs = {}
        for path in _files(root, "agents/*/sessions/*.jsonl"):
            if (path.parent.parent / "agent/openclaw-agent.sqlite").exists():
                continue
            if path.parent not in catalogs:
                data = small_json(path.parent / "sessions.json")
                catalogs[path.parent] = {
                    _str(meta.get("sessionId")): meta
                    for meta in data.values()
                    if isinstance(meta, dict) and _str(meta.get("sessionId"))
                }
            catalog = catalogs[path.parent]
            record = _pi(path, catalog)
            if (path.parent / "sessions.json").exists() and record.sid not in catalog:
                continue
            yield record


def _visible(content, *, google_parts: bool = False) -> str:
    if isinstance(content, str):
        return "" if content.strip().startswith(_INTERNAL) else content.strip()
    result = []
    for part in content if isinstance(content, list) else ():
        if not isinstance(part, dict) or part.get("thought") or part.get("thinking"):
            continue
        if part.get("type", "text" if google_parts else "") != "text":
            continue
        text = _str(part.get("text"))
        if text and not text.startswith(_INTERNAL):
            result.append(text)
    return "\n".join(result)


def _gemini_messages(path: Path) -> Iterator[tuple[str, str]]:
    # Resolve patches and rewinds before returning visible text. Avoid storing
    # tool payloads and refuse unbounded replay of very large single sessions.
    order = {}
    total = 0

    def put(key, role, content):
        nonlocal total
        text = _visible(content, google_parts=True) if role else ""
        total += len(text) - len(order.get(key, ("", ""))[1])
        if total > 8_000_000 or (len(order) >= 100_000 and key not in order):
            raise ValueError("Gemini session exceeds the in-memory replay limit")
        order[key] = role, text

    for row in lines(path):
        if "$rewindTo" in row:
            while order:
                key, (_, text) = order.popitem()
                total -= len(text)
                if key == row["$rewindTo"]:
                    break
            continue
        patch = row.get("$patch")
        if isinstance(patch, dict):
            updates = patch.get("updates")
            for change in updates if isinstance(updates, list) else [patch]:
                key = _str(change.get("id")) if isinstance(change, dict) else ""
                if key in order and "content" in change:
                    put(key, order[key][0], change["content"])
            continue
        meta = row.get("$set", row)
        if isinstance(meta, dict) and isinstance(meta.get("messages"), list):
            order.clear()
            total = 0
            entries = meta["messages"]
        else:
            entries = [row]
        for msg in entries:
            key = _str(msg.get("id")) if isinstance(msg, dict) else ""
            if key and len(key) <= 256:
                role = {"user": "user", "gemini": "assistant"}.get(_str(msg.get("type")))
                put(key, role, msg.get("displayContent", msg.get("content")))
    for role, text in order.values():
        if role and text:
            yield role, text


def messages(kind: str, path: Path) -> Iterator[tuple[str, str]]:
    if kind == "gemini":
        yield from _gemini_messages(path)
        return
    if kind == "codebuddy":
        for role, text in buddy_messages("workbuddy", path):
            if not text.startswith(_INTERNAL):
                yield role, text
        return
    # Preserve source history order. Branch/rewind markers do not imply that
    # all historical messages belong to the currently active context.
    for row in lines(path):
        if kind == "kimi":
            role, content = row.get("role"), row.get("content")
        elif kind == "qwen":
            role, msg = row.get("type"), row.get("message")
            if not isinstance(msg, dict):
                continue
            content = msg.get("parts")
        elif kind in ("pi", "openclaw") and row.get("type") == "message":
            msg = row.get("message")
            if not isinstance(msg, dict):
                continue
            role, content = msg.get("role"), msg.get("content")
        else:
            continue
        if role not in ("user", "assistant"):
            continue
        text = _visible(content, google_parts=kind == "qwen")
        if text:
            yield role, text
