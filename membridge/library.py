"""Shared UI and Skill project preferences."""
import hashlib
import json
import os
import tempfile
from contextlib import closing
from pathlib import Path
from .catalog import Catalog, SOURCES, short_title, write_config

NAMES = {
    "codex": "Codex",
    "claude": "Claude Code",
    "antigravity": "Antigravity",
    "antigravity-ide": "Antigravity IDE",
    "antigravity-cli": "Antigravity CLI",
    "dsh": "DeepSeek Harness",
    "workbuddy": "WorkBuddy",
    "qwen": "Qwen Code",
    "kimi": "Kimi CLI",
    "gemini": "Gemini CLI",
    "codebuddy": "CodeBuddy CLI",
    "openclaw": "OpenClaw",
    "portable": "通用 JSONL",
    "pi": "Pi",
}


def prefs(home):
    path = home / "config.json"
    if home.is_symlink() or path.is_symlink():
        raise ValueError("配置不能是符号链接")
    data = json.loads(path.read_text(encoding="utf8"))
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("project"), str)
        or not Path(data["project"]).is_absolute()
    ):
        raise ValueError("项目路径无效")
    return data


def update(home, **changes):
    data = prefs(home)
    data.update(changes)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf8", dir=home, delete=False) as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(f.name, home / "config.json")
    return data


def profiles(base):
    folders = base / "sets"
    paths = [base / "default"]
    if folders.is_dir() and not folders.is_symlink():
        paths.extend(sorted(folders.iterdir()))
    result = {}
    for path in paths:
        if not path.is_dir() or path.is_symlink() or not (path / "config.json").is_file():
            continue
        try:
            result[path] = prefs(path)
        except (OSError, ValueError):
            continue
    return result


def label(cfg):
    return short_title(cfg.get("display_name") or Path(cfg["project"]).name or cfg["project"])


def add_profile(base, path, sources, historical=False):
    project = Path(path).resolve(strict=not historical)
    if (not historical and not project.is_dir()) or not sources or not set(sources) <= SOURCES.keys():
        raise ValueError("请选择来源和有效目录")
    matches = [h for h, c in profiles(base).items() if Path(c["project"]).resolve() == project]
    if matches:
        if len(matches) > 1:
            raise ValueError("该目录有多个独立配置，请在已有配置中管理来源。")
        home = matches[0]
        old = prefs(home)
        roots = dict(old["sources"])
        from bridge import source_path

        for key in sources:
            roots.setdefault(key, str(source_path(key)))
        if roots != old["sources"]:
            update(home, sources=roots, skill_access="off")
        return home
    if (base / "sets").is_symlink():
        raise ValueError("配置目录不能是符号链接")
    home = base / "sets" / hashlib.sha256(str(project).encode()).hexdigest()[:16]
    if home.is_symlink():
        raise ValueError("配置目录异常")
    write_config(home, project, sources, historical=historical)
    return home


def overview(home, inventory=None):
    cfg = prefs(home)
    with closing(Catalog(home)) as cat:
        report = cat.refresh(inventory)
        rows = [
            cat._public(row) for row in cat.db.execute("SELECT * FROM links ORDER BY mtime DESC, id")
        ]
    for row in rows:
        row.update(home=home, star=row["id"] in cfg.get("stars", []))
    return rows, report


def edit_item(home, uid, *, title=None, tags=None, star=None):
    p = prefs(home)
    changes = {}
    if star is not None:
        keys = set(p.get("stars", []))
        if star:
            keys.add(uid)
        else:
            keys.discard(uid)
        changes["stars"] = sorted(keys)
    clean_tags = (
        list(dict.fromkeys(short_title(t)[:28] for t in tags if t.strip()))[:6]
        if tags is not None
        else None
    )
    for key, val in (
        ("titles", short_title(title) if title is not None else None),
        ("tags", clean_tags),
    ):
        if val is not None:
            values = p.get(key, {})
            if val:
                values[uid] = val
            else:
                values.pop(uid, None)
            changes[key] = values
    return update(home, **changes)


def active_profile(base, cwd):
    cwd = Path(cwd).resolve(strict=True)
    found = []
    for home, cfg in profiles(base).items():
        if cfg.get("inbox"):
            continue
        depth = -1
        for entry in [cfg["project"], *cfg.get("aliases", [])]:
            root = Path(entry).expanduser().resolve()
            if root == cwd or root in cwd.parents:
                depth = max(depth, len(root.parts))
        if depth >= 0:
            found.append((depth, home, cfg))
    if not found:
        raise ValueError("当前目录尚未导入。请在 MemBridge 中导入项目并设置接入权限。")
    best = [item for item in found if item[0] == max(t[0] for t in found)]
    if len(best) != 1:
        raise ValueError("同一目录有多个配置，请用固定项目的 MCP。")
    _, home, cfg = best[0]
    access = cfg.get("skill_access", "off")
    if access not in ("titles", "read"):
        raise ValueError("请在当前项目的「接入 AI」中开启 Skill 访问。")
    return home, access


def use_skill(
    base, cwd, *, query="", source="", uid=None, limit=4, start=0, budget=1800, offset=0, body=False
):
    home, access = active_profile(base, cwd)
    if (uid is not None or body) and access != "read":
        raise ValueError("当前项目只分享标题和标签。读取正文需在「接入 AI」中单独开启。")
    with closing(Catalog(home)) as cat:
        if uid is not None:
            return cat.read(uid, start, limit, budget)
        return cat.search(query, source, limit, body, offset)


def assign(home, dest, uid, source):
    """Move a local unknown-session reference; never mutate a native log."""
    origin, target = prefs(home), prefs(dest)
    if not origin.get("inbox") or target.get("inbox") or dest not in profiles(home.parent.parent):
        raise ValueError("目标项目不正确")
    if source not in origin["sources"] or uid not in origin.get("include_unassigned", []):
        raise ValueError("该条目已移动")
    with closing(Catalog(home)) as cat:
        cat.refresh()
        if not cat.db.execute(
            "SELECT 1 FROM links WHERE id=? AND source=? AND project=''", (uid, source)
        ).fetchone():
            raise ValueError("会话来源已变更，请刷新后再试")
    roots = dict(target["sources"])
    if source in roots and roots[source] != origin["sources"][source]:
        raise ValueError("项目配置使用了同名来源的不同数据目录")
    roots[source] = origin["sources"][source]
    target.update(
        sources=roots,
        skill_access="off",
        include_unassigned=sorted(set(target.get("include_unassigned", [])) | {uid}),
    )
    origin["include_unassigned"].remove(uid)
    if uid in origin.get("stars", []):
        origin["stars"].remove(uid)
        target["stars"] = sorted(set(target.get("stars", [])) | {uid})
    for k in ("tags", "titles"):
        if uid in origin.get(k, {}):
            target.setdefault(k, {})[uid] = origin[k].pop(uid)
    update(dest, **target)
    update(home, **origin)
