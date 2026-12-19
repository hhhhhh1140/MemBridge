"""Run inside the current project. Never switch to another project on a miss."""
import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "runtime" if (HERE / "runtime").is_dir() else HERE.parents[2]))
from membridge.library import use_skill


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="op", required=True)
    search = sub.add_parser("search")
    search.add_argument("query", nargs="?", default="")
    search.add_argument("--source", default="")
    search.add_argument("--offset", type=int, default=0)
    search.add_argument("--body", action="store_true")
    read = sub.add_parser("read")
    read.add_argument("uid")
    read.add_argument("--start", type=int, default=0)
    read.add_argument("--budget", type=int, default=1800)
    for cmd in (read, search):
        cmd.add_argument("--limit", type=int, default=4)
    args = vars(parser.parse_args())
    args.pop("op")
    try:
        result = use_skill(Path.home() / ".membridge", Path.cwd(), **args)
        print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 1
    except (sqlite3.Error, OSError, TypeError, KeyError):
        print("无法打开本机项目索引，请在 MemBridge 中检查来源和项目设置。", file=sys.stderr)
        return 1


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
