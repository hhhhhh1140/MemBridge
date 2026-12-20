"""One directory per project. No transcript text is inserted into SQLite."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

from . import primary, domestic, extended, portable
from .common import Record, allowed, scanning

# Explicit opt-in only. Do not discover new providers behind the user's back.
SOURCES = {
    "codex": (primary, "codex", "~/.codex"),
    "claude": (primary, "claude", "~/.claude"),
    "antigravity": (primary, "antigravity", "~/.gemini/antigravity"),
    "antigravity-ide": (primary, "antigravity", "~/.gemini/antigravity-ide"),
    "antigravity-cli": (primary, "antigravity", "~/.gemini/antigravity-cli"),
    "dsh": (domestic, "dsh", "~/.dsh"),
    "workbuddy": (domestic, "workbuddy", "~/.workbuddy"),
    "qwen": (extended, "qwen", "~/.qwen"),
    "kimi": (extended, "kimi", "~/.kimi"),
    "gemini": (extended, "gemini", "~/.gemini"),
    "codebuddy": (extended, "codebuddy", "~/.codebuddy"),
    "pi": (extended, "pi", "~/.pi/agent"),
    "portable": (portable, "portable", "~/.membridge/import"),
    "openclaw": (extended, "openclaw", "~/.openclaw"),
}
ENV_ROOTS = {"dsh": "DSH_HOME", "codex": "CODEX_HOME", "claude": "CLAUDE_CONFIG_DIR"}
_SCHEMA = """CREATE TABLE IF NOT EXISTS links(
  id TEXT PRIMARY KEY, source TEXT NOT NULL, sid TEXT NOT NULL, title TEXT NOT NULL,
  project TEXT NOT NULL, path TEXT NOT NULL, mtime INTEGER, size INTEGER, inode INTEGER
) WITHOUT ROWID"""
_KEYS = re.compile(
    r"(?i)\b(?:sk-[a-z0-9_-]{12,}|gh[pousr]_[a-z0-9_]{16,}|github_pat_[a-z0-9_]{12,}|AKIA[A-Z0-9]{16}|AIza[a-z0-9_-]{25,}|xox[baprs]-[a-z0-9-]{10,})\b"
)
_FIELDS = re.compile(
    r"""(?i)(\b(?:authorization|bearer|password|passwd|api[-_ ]?key|(?:access_)?token|secret|cookie|密码|密钥)\b["']?\s*[:=]?\s*(?:bearer\s+)?["']?)[^\s,"'}]{4,}"""
)
_BLOCK = re.compile(
    r"-----BEGIN [^-\n]*PRIVATE KEY-----.*?(?:-----END [^-\n]*PRIVATE KEY-----|\Z)", re.S
)


def scrub(text: str) -> str:
    text = _BLOCK.sub("[REDACTED]", text)
    text = _KEYS.sub("[REDACTED]", text)
    text = _FIELDS.sub(r"\1[REDACTED]", text)
    return "".join(c for c in text if c.isprintable() or c in "\n\t").strip()


def short_title(text):
    return " ".join(scrub(text).split())[:120]


def pointer(source: str, sid: str, path: Path, root: Path) -> str:
    # Titles are mutable, and different projects can reuse the same native ID.
    payload = json.dumps([source, sid, str(path.relative_to(root))], ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()[:20]


def write_config(home, project, sources, *, historical=False):
    if not historical and not project.is_dir():
        raise ValueError("项目目录不存在")
    home.mkdir(parents=True, mode=0o700, exist_ok=True)
    roots = {}
    for source in sources:
        default = SOURCES[source][2]
        path = os.environ.get(ENV_ROOTS[source], default) if source in ENV_ROOTS else default
        path = path or default
        roots[source] = str(Path(path).expanduser().resolve())
    config = {
        "project": str(project.resolve()),
        "aliases": [],
        "sources": roots,
        "include_unassigned": [],
        "exclude": [],
        "titles": {},
        "tags": {},
    }
    with (home / "config.json").open("x", encoding="utf8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return config


class Catalog:
    def __init__(self, home: Path):
        self.home = home
        with (home / "config.json").open(encoding="utf8") as f:
            cfg = json.load(f)
        if not isinstance(cfg, dict) or not isinstance(cfg.get("sources"), dict):
            raise ValueError("配置无效")
        all_paths = [cfg["project"], *cfg.get("aliases", []), *cfg["sources"].values()]
        if any(not isinstance(x, str) or not Path(x).expanduser().is_absolute() for x in all_paths):
            raise ValueError("项目和数据源必须为绝对路径")
        self.project = Path(cfg["project"]).expanduser().resolve()
        self.projects = {
            self.project,
            *(Path(p).expanduser().resolve() for p in cfg.get("aliases", [])),
        }
        self.roots = {
            source: Path(path).expanduser().resolve() for source, path in cfg["sources"].items()
        }
        if not self.roots or not set(self.roots) <= SOURCES.keys():
            raise ValueError("来源未指定或不支持")
        self.include = set(cfg.get("include_unassigned", []))
        self.exclude = set(cfg.get("exclude", []))
        self.titles = cfg.get("titles", {})
        self.tags = cfg.get("tags", {})
        self.file = home / "links.sqlite"
        if self.file.is_symlink():
            raise ValueError("不能使用符号链接作为索引")
        self.db = sqlite3.connect(self.file, timeout=4)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA trusted_schema=OFF")
        self.db.execute("PRAGMA secure_delete=ON")
        self.db.execute(_SCHEMA)
        self.issues = []
        self.pending = []

    def close(self):
        self.db.close()

    def refresh(self, inventory=None):
        """Rescan metadata only on demand. Fail closed on unreadable providers."""
        started = perf_counter()
        self.issues, self.pending = [], []
        stats, active = {}, {}
        # Serialize reconciliation between different stdio clients.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            old = {r["id"]: tuple(r) for r in self.db.execute("SELECT * FROM links")}
            for name, root in self.roots.items():
                module, kind, _ = SOURCES[name]
                stats[name] = 0
                if not root.is_dir():
                    self.issues.append(f"{name}: 未找到数据目录")
                    continue
                # Cache includes only previously authorized rows; readers may
                # still query separate metadata stores for delayed title edits.
                cache = {
                    path: (mtime, size, ino, Record(Path(path), sid, title, project))
                    for uid, src, sid, title, project, path, mtime, size, ino in old.values()
                    if src == name and uid not in self.include
                }
                try:
                    with scanning(root, cache):
                        # One transient snapshot per provider in a multi-project
                        # desktop refresh. Never reuse snapshots across tool calls.
                        if inventory is None:
                            discovered = module.records(kind, root)
                        else:
                            if (name, root) not in inventory:
                                inventory[name, root] = list(module.records(kind, root))
                            discovered = inventory[name, root]
                        for r in discovered:
                            if r.disabled or not allowed(r.path):
                                continue
                            try:
                                uid = pointer(name, r.sid, r.path, root)
                                if uid in self.exclude:
                                    continue
                                if r.project:
                                    if (
                                        not Path(r.project).is_absolute()
                                        or Path(r.project).resolve() not in self.projects
                                    ):
                                        continue
                                elif uid not in self.include:
                                    self.pending.append(
                                        {
                                            "source": name,
                                            "id": uid,
                                            "sid": r.sid,
                                            "title": short_title(r.title),
                                        }
                                    )
                                    continue
                                st = r.path.stat()
                                active[uid] = (
                                    uid,
                                    name,
                                    r.sid,
                                    short_title(r.title),
                                    r.project,
                                    str(r.path),
                                    st.st_mtime_ns,
                                    st.st_size,
                                    st.st_ino,
                                )
                                stats[name] += 1
                            except (OSError, ValueError, RuntimeError):
                                self.issues.append(f"{name}: 跳过无效路径")
                except (OSError, sqlite3.Error, ValueError, TypeError, RuntimeError) as exc:
                    reason = "请安装 zstandard" if "缺少 zstandard" in str(exc) else type(exc).__name__
                    self.issues.append(f"{name}: 读取不完整 ({reason})")
            removed = old.keys() - active.keys()
            changed = [v for k, v in active.items() if old.get(k) != v]
            self.db.executemany("DELETE FROM links WHERE id=?", [(k,) for k in removed])
            self.db.executemany("INSERT OR REPLACE INTO links VALUES(?,?,?,?,?,?,?,?,?)", changed)
        return {
            "counts": stats,
            "updated": len(changed),
            "removed": len(removed),
            "unassigned": len(self.pending),
            "warnings": self.issues[:10],
            "index_bytes": self.file.stat().st_size,
            "elapsed_ms": round(1000 * (perf_counter() - started), 2),
        }

    def _public(self, row):
        uid = row["id"]
        title = self.titles.get(uid) or row["title"]
        tags = self.tags.get(uid, [])
        tags = (
            [short_title(t)[:28] for t in tags[:6] if isinstance(t, str)]
            if isinstance(tags, list)
            else []
        )
        return {
            "id": uid,
            "source": row["source"],
            **({"tags": tags} if tags else {}),
            "title": short_title(title) or f"未命名 · {uid[:6]}",
            "updated": datetime.fromtimestamp(row["mtime"] / 1e9, timezone.utc).isoformat(
                timespec="seconds"
            ),
        }

    def _messages(self, row):
        source = row["source"]
        module, kind, _ = SOURCES[source]
        path = Path(row["path"])
        root = self.roots[source]
        with scanning(root, {}):
            if not allowed(path) or pointer(source, row["sid"], path, root) != row["id"]:
                raise ValueError("无效的会话引用")
            st = path.stat()
            if (st.st_ino, st.st_size, st.st_mtime_ns) != (row["inode"], row["size"], row["mtime"]):
                raise ValueError("会话已变动，请重查")
            for i, (role, text) in enumerate(module.messages(kind, path), 1):
                if role in ("user", "assistant") and text:
                    yield i, role, text

    def search(self, query="", source="", limit=8, body=False, offset=0):
        """Title search is default. Deep search scans a bounded recent page."""
        if source and source not in self.roots:
            raise ValueError("此项目未启用该来源")
        if not 1 <= limit <= 20 or offset < 0 or len(query) > 256:
            raise ValueError("检索参数越界")
        q = query.strip().lower()
        if body and not q:
            raise ValueError("正文检索需要关键词")
        self.refresh()
        rows = self.db.execute(
            "SELECT * FROM links WHERE ?='' OR source=? ORDER BY mtime DESC,id", (source, source)
        )
        results, examined = [], 0
        next_offset = None
        for pos, row in enumerate(rows):
            if pos < offset:
                continue
            if len(results) >= limit or (body and examined == 12):
                next_offset = pos
                break
            examined += 1
            item = self._public(row)
            if not body:
                if (
                    not q
                    or q == item["id"]
                    or q in " ".join([item["title"], *item.get("tags", [])]).lower()
                ):
                    results.append(item)
                continue
            try:
                for i, role, text in self._messages(row):
                    if q in text.lower():
                        clean = scrub(text)
                        hit = clean.lower().find(q)
                        if hit < 0:
                            continue
                        item.update(
                            message=i, role=role, snippet=clean[max(0, hit - 56) : hit + len(q) + 80]
                        )
                        results.append(item)
                        break
            except (OSError, ValueError, RuntimeError, TypeError):
                self.issues.append(f"{row['source']}: 无法读取会话")
        return {
            "project": self.project.name,
            "results": results,
            "next_offset": next_offset,
            "warnings": self.issues[:5],
        }

    def read(self, uid, start=0, limit=4, budget=2400):
        if not (1 <= limit <= 12 and 1 <= budget <= 6000 and start >= 0):
            raise ValueError("读取参数越界")
        self.refresh()
        row = self.db.execute("SELECT * FROM links WHERE id=?", (uid,)).fetchone()
        if not row:
            raise ValueError("当前项目没有此会话或源文件已移除")
        selected = deque(maxlen=limit)
        for i, role, text in self._messages(row):
            if i < start:
                continue
            selected.append((i, role, text))
            if start and len(selected) == limit:
                break
        # For a tail request give priority to the most recent message.
        result, left = [], budget
        for i, role, text in selected if start else reversed(selected):
            if not left:
                break
            clean = scrub(text)
            excerpt = clean[:left] if start else clean[-left:]
            result.append(
                {"message": i, "role": role, "text": excerpt, "truncated": len(clean) > left}
            )
            left -= len(excerpt)
        if not start:
            result.reverse()
        return {**self._public(row), "messages": result, "warnings": self.issues[:5]}
