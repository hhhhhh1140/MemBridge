"""MCP Apps entrypoints. Only the host component gets the title index."""
import base64
import hashlib
import json
import sqlite3
from pathlib import Path

from . import server
from .library import NAMES, label, overview, profiles

URI = "ui://membridge/projects.html"
MIME = "text/html;profile=mcp-app"
RESOURCE = {"uri": URI, "name": "MemBridge", "mimeType": MIME}
CAPS = {**server.CAPS, "resources": {"listChanged": False, "subscribe": False}}


def projects(base):
    groups, inventory, failures = [], {}, 0
    for home, cfg in profiles(base).items():
        if cfg.get("inbox") or cfg.get("skill_access") not in ("titles", "read"):
            continue
        try:
            rows, report = overview(home, inventory)
            failures += int(bool(report["warnings"]))
            items = [
                {
                    **{k: row[k] for k in ("id", "title", "updated", "star")},
                    "tags": row.get("tags", []),
                    "source": NAMES[row["source"]],
                }
                for row in rows
            ]
            groups.append(
                {
                    "key": hashlib.sha256(home.name.encode()).hexdigest()[:16],
                    "label": label(cfg),
                    "pinned": bool(cfg.get("pinned")),
                    "read": cfg["skill_access"] == "read",
                    "items": items,
                }
            )
        except (ValueError, OSError, KeyError, TypeError, sqlite3.Error):
            failures += 1
    groups.sort(
        key=lambda g: (g["pinned"], g["items"][0]["updated"] if g["items"] else ""), reverse=True
    )
    return {"groups": groups, "warnings": failures}


def icons():
    encoded = base64.b64encode(Path(__file__).with_name("icon.svg").read_bytes()).decode("ascii")
    return [{"src": "data:image/svg+xml;base64," + encoded, "mimeType": "image/svg+xml"}]


def specs():
    entry = server._tool("membridge_projects", "打开 MemBridge 跨 AI 项目树，查找会话或选取接续引用。", {})
    entry.update(
        title="MemBridge",
        icons=icons(),
        _meta={
            "ui": {"resourceUri": URI},
            "openai/ui": {"entrypoints": [{"type": "thread"}, {"type": "global"}]},
            "com.google.antigravity/ui": {
                "entrypoints": [
                    {"type": "aux_pane", "title": "MemBridge"},
                    {"type": "global", "title": "MemBridge"},
                ]
            },
        },
    )
    data = server._tool("membridge_index", "仅供内嵌面板加载标题索引。", {})
    data["_meta"] = {"ui": {"visibility": ["app"]}}
    return [entry, data]


def handle(base, method, params):
    if method == "tools/list":
        return {"tools": specs()}
    if method == "resources/list":
        return {"resources": [{**RESOURCE, "icons": icons()}]}
    if method == "resources/templates/list":
        return {"resourceTemplates": []}
    if method == "resources/read" and params.get("uri") == URI:
        html = Path(__file__).with_name("panel.html").read_text(encoding="utf8")
        return {
            "contents": [
                {
                    **RESOURCE,
                    "text": html,
                    "_meta": {
                        "ui": {
                            "csp": {"connectDomains": [], "resourceDomains": []},
                            "prefersBorder": False,
                        }
                    },
                }
            ]
        }
    if method != "tools/call" or params.get("arguments", {}) != {}:
        return None
    name = params.get("name")
    if name == "membridge_projects":
        return {
            "content": [{"type": "text", "text": "MemBridge 项目目录。无面板时使用 membridge Skill 在当前项目搜索。"}]
        }
    if name == "membridge_index":
        # Some CLI hosts ignore visibility hints. Keep even titles out of model-facing content.
        return {
            "content": [{"type": "text", "text": "目录已刷新。"}],
            "_meta": {"membridge/index": projects(base)},
        }
    return None
