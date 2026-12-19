"""CLI entry point. The same file can be launched by a local MCP client."""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from membridge.catalog import Catalog, SOURCES, ENV_ROOTS, write_config
from membridge.common import scanning, allowed
from membridge.demo import demo
from membridge.server import serve


def cli():
    p = argparse.ArgumentParser(description="MemBridge · 项目会话索引与只读检索")
    p.add_argument(
        "--home",
        type=Path,
        default=Path.home() / ".membridge" / "default",
        help="每个项目使用独立索引目录，默认 ~/.membridge/default",
    )
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("sources", help="列出来源与默认目录，不读取聊天")
    for name, help_text in [("projects", "只列出来源中发现的目录和会话数，不保存索引"), ("init", "新建一个项目的授权配置，不读取聊天")]:
        cmd = sub.add_parser(name, help=help_text)
        cmd.add_argument("--sources", choices=tuple(SOURCES), nargs="+", required=True)
        if name == "init":
            cmd.add_argument("--project", type=Path, required=True)
    sub.add_parser("sync", help="按配置刷新本地目录，显示统计")
    sub.add_parser("pending", help="仅在终端列出所选来源中没有可靠项目的会话标题")
    q = sub.add_parser("search", help="查标题或列最近会话，--body 临时查正文")
    q.add_argument("query", nargs="?", default="")
    q.add_argument("--source", choices=tuple(SOURCES), default="")
    q.add_argument("--body", action="store_true")
    q.add_argument("--limit", type=int, default=8)
    q.add_argument("--offset", type=int, default=0)
    read = sub.add_parser("read", help="按索引 ID 读取片段")
    read.add_argument("id")
    read.add_argument("--start", type=int, default=0, help="从 1 开始，0 取最后几条")
    read.add_argument("--limit", type=int, default=4)
    read.add_argument("--budget", type=int, default=2400)
    for name, text in [("serve", "通过标准输入输出提供 MCP 服务"), ("config", "打印 MCP 配置示例，不写客户端")]:
        cmd = sub.add_parser(name, help=text)
        cmd.add_argument("--allow-read", action="store_true", help="允许 MCP 按需读取和检索聊天正文")
    sub.add_parser("demo", help="在临时目录运行演示").add_argument("--count", type=int, default=6)
    return p.parse_args()


def source_path(name):
    default = SOURCES[name][2]
    path = os.environ.get(ENV_ROOTS[name]) if name in ENV_ROOTS else default
    return Path(path or default).expanduser().resolve()


def projects(sources):
    counts = defaultdict(Counter)
    missing, errors = Counter(), {}
    for name in dict.fromkeys(sources):
        module, kind, _ = SOURCES[name]
        root = source_path(name)
        if not root.is_dir():
            errors[name] = "未找到目录"
            continue
        try:
            with scanning(root, {}):
                for rec in module.records(kind, root):
                    if rec.disabled or not allowed(rec.path):
                        continue
                    if rec.project and Path(rec.project).is_absolute():
                        counts[str(Path(rec.project).resolve())][name] += 1
                    else:
                        missing[name] += 1
        except (OSError, ValueError, RuntimeError, sqlite3.Error, TypeError) as e:
            errors[name] = "请安装 zstandard" if "缺少 zstandard" in str(e) else type(e).__name__
    return {"projects": counts, "unassigned": missing, "warnings": errors}


def snippets(home, allow_read):
    cmd = sys.executable
    args = ["-B", str(Path(__file__).resolve()), "--home", str(home), "serve"]
    if allow_read:
        args.append("--allow-read")
    js = lambda x: json.dumps(x, ensure_ascii=False)
    short = {"command": cmd, "args": args}
    print("# Codex · TOML\n[mcp_servers.membridge]\ncommand =", js(cmd), "\nargs =", js(args))
    print("\n# Antigravity / WorkBuddy / Claude Code · JSON")
    print(json.dumps({"mcpServers": {"membridge": short}}, ensure_ascii=False, indent=2))
    print("\n# DeepSeek Harness · YAML 插件项")
    print("- id: mcp-membridge\n  name: '@deepseek-ai/dsh-mcp-client'\n  config:")
    print("    serverName: membridge\n    transport: stdio\n    toolLoading: on-demand")
    print("    command:", js(cmd))
    print("    args:", js(args))


def run(args):
    cmd = args.command
    if cmd == "sources":
        return {
            name: {"path": str(source_path(name)), "exists": source_path(name).is_dir()}
            for name in SOURCES
        }
    if cmd == "demo":
        if not 1 <= args.count <= 5000:
            raise ValueError("请使用 1 至 5000 条模拟记录")
        return demo(args.count)
    if cmd == "projects":
        return projects(args.sources)
    home = args.home.expanduser().resolve()
    if cmd == "init":
        write_config(home, args.project.expanduser(), args.sources)
        return {
            "config": str(home / "config.json"),
            "project": str(args.project.expanduser().resolve()),
            "sources": args.sources,
        }
    if cmd == "config":
        return snippets(home, args.allow_read)
    if not (home / "config.json").is_file():
        raise ValueError("尚未初始化，请先执行 init --project <项目路径> --sources <来源...>")
    if cmd == "serve":
        return serve(home, args.allow_read)
    with closing(Catalog(home)) as cat:
        if cmd == "sync":
            return cat.refresh()
        if cmd == "pending":
            cat.refresh()
            return {"unassigned": cat.pending, "warnings": cat.issues}
        if cmd == "search":
            return cat.search(args.query, args.source, args.limit, args.body, args.offset)
        if cmd == "read":
            return cat.read(args.id, args.start, args.limit, args.budget)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        result = run(cli())
        if result is not None:
            print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, KeyError, TypeError, ValueError, RuntimeError, sqlite3.Error) as e:
        print("MemBridge:", e, file=sys.stderr)
        sys.exit(1)
