"""Explicit, one-shot import by verified project path. Prints counts only."""
from __future__ import annotations
import argparse
import os
import json
from collections import Counter, defaultdict
from pathlib import Path
from membridge.common import scanning, allowed
from membridge.catalog import SOURCES, pointer
from membridge.library import add_profile, overview, profiles, prefs, update
from bridge import source_path


def organize(base, sources):
    groups = defaultdict(set)
    unknown = defaultdict(list)
    seen, excluded, inventory = Counter(), Counter(), {}
    assigned = {
        key
        for c in profiles(base).values()
        if not c.get("inbox")
        for key in c.get("include_unassigned", [])
    }
    for name in dict.fromkeys(sources):
        root = source_path(name)
        if not root.is_dir():
            continue
        mod, kind, _ = SOURCES[name]
        with scanning(root, {}):
            rows = list(mod.records(kind, root))
            inventory[name, root] = rows
            for row in rows:
                if not allowed(row.path):
                    continue
                seen[name] += 1
                if row.disabled:
                    excluded[name] += 1
                elif row.project and Path(row.project).is_absolute():
                    groups[Path(row.project).resolve()].add(name)
                else:
                    key = pointer(name, row.sid, row.path, root)
                    if key not in assigned:
                        unknown[name].append(key)
    for path, keys in groups.items():
        add_profile(base, path, sorted(keys), historical=True)
    if unknown:
        inbox = base / "sets" / "inbox"
        if inbox.is_symlink() or (base / "sets").is_symlink():
            raise ValueError("配置目录异常")
        if not (inbox / "config.json").exists():
            from membridge.catalog import write_config

            write_config(inbox, base, sorted(unknown))
        cfg = prefs(inbox)
        roots = cfg["sources"]
        roots.update({k: str(source_path(k)) for k in unknown})
        ids = set(cfg.get("include_unassigned", []))
        ids.update(i for items in unknown.values() for i in items)
        update(
            inbox,
            display_name="待归类",
            inbox=True,
            include_unassigned=sorted(ids),
            sources=roots,
            skill_access="off",
        )
    stats = Counter()
    for h, c in profiles(base).items():
        rows, report = overview(h, inventory)
        stats["bytes"] += report["index_bytes"]
        stats["pending" if c.get("inbox") else "grouped"] += len(rows)
        stats["titled"] += sum(not r["title"].startswith("未命名 ·") for r in rows)
        stats["warnings"] += len(report["warnings"])
    return dict(
        detected=seen,
        excluded=excluded,
        projects=len(groups),
        historical=sum(not p.is_dir() for p in groups),
        **stats,
    )


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--sources", nargs="+", choices=tuple(SOURCES), required=True)
    args = parser.parse_args()
    print(json.dumps(organize(Path.home() / ".membridge", args.sources), ensure_ascii=False))
