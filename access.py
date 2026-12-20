"""Set shared local project permissions without opening a separate application."""
import argparse
import os
from pathlib import Path

from membridge.library import profiles, update


def set_access(base, project, level):
    if level not in ("off", "titles", "read"):
        raise ValueError("不支持的权限")
    target = Path(project).expanduser().resolve()
    matches = [
        home
        for home, cfg in profiles(base).items()
        if not cfg.get("inbox") and Path(cfg["project"]).resolve() == target
    ]
    if len(matches) != 1:
        raise ValueError("请指定已导入、唯一的项目根目录。")
    update(matches[0], skill_access=level)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("project", type=Path)
    parser.add_argument("level", choices=["titles", "read", "off"])
    args = parser.parse_args()
    try:
        set_access(Path.home() / ".membridge", args.project, args.level)
    except ValueError as exc:
        parser.error(str(exc))
    print("项目权限已更新。请刷新客户端内的 MemBridge 面板。")
