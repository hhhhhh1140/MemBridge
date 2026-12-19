"""Portable, file-only provider. A harness can publish pointers without Python plugins."""
from __future__ import annotations

from pathlib import Path

from .common import Record, allowed, lines


def records(kind: str, root: Path):
    # Only use relative paths under an explicitly configured export directory.
    # Keep the most recent manifest record for edits and tombstones.
    latest = {}
    for item in lines(root / "index.jsonl"):
        sid = item.get("id")
        if isinstance(sid, str) and 0 < len(sid) <= 160:
            latest[sid] = item
    for sid, item in latest.items():
        link = item.get("path")
        if item.get("deleted") or not isinstance(link, str) or not link or "\0" in link:
            continue
        rel = Path(link)
        if (
            rel.is_absolute()
            or ".." in rel.parts
            or rel.suffix != ".jsonl"
            or rel == Path("index.jsonl")
        ):
            continue
        path = root / rel
        project, title = item.get("project"), item.get("title", "")
        if (
            not isinstance(project, str)
            or not Path(project).is_absolute()
            or not isinstance(title, str)
            or not allowed(path)
        ):
            continue
        yield Record(path, sid, title, project)


def messages(kind: str, path: Path):
    for row in lines(path):
        role, content = row.get("role"), row.get("content")
        if role not in ("user", "assistant") or row.get("hidden") or row.get("internal"):
            continue
        if isinstance(content, list):
            content = "\n".join(
                b["text"]
                for b in content
                if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str)
            )
        if isinstance(content, str) and content.strip():
            yield role, content.strip()
