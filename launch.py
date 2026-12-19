"""An optional interactive console for macOS, also runnable in another terminal."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from bridge import projects, snippets, source_path
from membridge.catalog import Catalog, SOURCES, scrub, write_config
from membridge.demo import demo


def show_metric(result):
    print("\n" + "   ".join(f"{k} × {v}" for k, v in result["counts"].items()))
    print(
        f"索引 {result['index_bytes']/1024:.1f} KiB  ·  {result['elapsed_ms']} ms  ·  "
        f"更新 {result['updated']}  ·  移除 {result['removed']}  ·  未分配 {result['unassigned']}"
    )
    for warning in result["warnings"]:
        print("  !", warning)


def choose(items, prompt):
    value = input(prompt).strip()
    if value.isdecimal() and 1 <= int(value) <= len(items):
        return items[int(value) - 1]
    return None


def setup(base):
    names = [name for name in SOURCES if source_path(name).is_dir()]
    if not names:
        print("没有发现默认目录，可通过命令行建立自定义来源。")
        return None
    print("\n仅检查所选来源。可能解析其他项目日志的头尾以判断归属，不保存正文。")
    print("目录存在不代表会话格式兼容。")
    for i, name in enumerate(names, 1):
        print(f"  {i:2}  {name}")
    values = input("选择来源编号，用空格分隔，回车返回  › ").split()
    if not values or any(not v.isdecimal() or not 1 <= int(v) <= len(names) for v in values):
        return None
    selected = list(dict.fromkeys(names[int(v) - 1] for v in values))
    discovery = projects(selected)
    for name, reason in discovery["warnings"].items():
        print(name, reason)
    if discovery["unassigned"]:
        print("没有可靠项目目录，暂不收录", dict(discovery["unassigned"]))
    choices = sorted(discovery["projects"], key=lambda k: -sum(discovery["projects"][k].values()))
    if not choices:
        print("未找到可识别的项目。手动关联未分配会话的方法见 README。")
        return None
    for i, folder in enumerate(choices, 1):
        counts = discovery["projects"][folder]
        print(f"\n  {i:2}  {scrub(folder)}")
        print("      " + "   ".join(f"{name} × {n}" for name, n in counts.items()))
    print("\n选定后仅在 ~/.membridge/sets/ 下保存此项目的配置与目录索引，不改客户端。")
    folder = choose(choices, "选择项目编号，回车取消  › ")
    if not folder:
        return None
    tag = hashlib.sha256(json.dumps([folder, sorted(selected)]).encode()).hexdigest()[:16]
    home = base / tag
    if not (home / "config.json").exists():
        write_config(home, Path(folder), selected)
    return home


def existing(base):
    homes = sorted(f.parent for f in base.glob("*/config.json") if f.is_file())
    if not homes:
        print("还没有通过本向导创建的项目。")
        return None
    for i, home in enumerate(homes, 1):
        data = json.loads((home / "config.json").read_text(encoding="utf8"))
        print(f"  {i}  {scrub(data['project'])}   {' / '.join(data['sources'])}")
    return choose(homes, "选择编号，回车取消  › ")


def browse(home):
    print("\n配置目录", home)
    with closing(Catalog(home)) as cat:
        print("项目", scrub(str(cat.project)))
        show_metric(cat.refresh())
    label = "回车列最近 · 输入关键词查标题 · /查 关键词 临时查正文 · /配置 · /返回"
    while True:
        print("\n" + label)
        text = input("› ").strip()
        if text == "/返回":
            return
        if text == "/配置":
            print("配置只会打印到终端。云端模型可能收到 MCP 工具返回的标题和原文。")
            mode = input("1 仅标题   2 可按需读正文   回车取消  › ").strip()
            if mode in ("1", "2"):
                snippets(home, mode == "2")
            continue
        body = text.startswith("/查 ")
        query = text[3:].strip() if body else text
        offset = 0
        while True:
            with closing(Catalog(home)) as cat:
                page = cat.search(query, body=body, offset=offset)
            for warning in page["warnings"]:
                print("  !", warning)
            if not page["results"]:
                print("本页没有匹配结果。")
            for i, hit in enumerate(page["results"], 1):
                print(
                    f"  {i:2}  {hit['updated'][:10]}  {hit['source']:<16} {hit['title']}   {hit['id']}"
                )
                if body:
                    print("      " + hit["snippet"].replace("\n", " "))
            more = page["next_offset"] is not None
            prompt = "输入编号读取片段" + (" · n 下一页" if more else "") + " · 回车重新搜索  › "
            action = input(prompt).strip()
            if more and action == "n":
                offset = page["next_offset"]
                continue
            if action.isdecimal() and 1 <= int(action) <= len(page["results"]):
                hit = page["results"][int(action) - 1]
                with closing(Catalog(home)) as cat:
                    parts = cat.read(hit["id"], start=hit.get("message", 0))["messages"]
                for part in parts:
                    print(f"\n{part['role']}  ·  #{part['message']}")
                    print(part["text"])
                if not parts:
                    print("未读取到可见文字，请确认格式。")
            break


def main():
    base = Path.home() / ".membridge/sets"
    print("\n  MemBridge  /  本机会话目录\n  不启动后台监控，不连接模型，不自动修改客户端。")
    while True:
        print("\n  1  模拟演示，不读取个人会话\n  2  选择来源和项目，建立本地索引\n  3  打开已建立的项目\n  0  退出")
        choice = input("\n› ").strip()
        try:
            if choice == "1":
                r = demo(30)
                print("\n模拟数据，共 30 条会话。首次扫描与再次扫描")
                show_metric(r["cold"])
                show_metric(r["warm"])
                print(
                    "\n按标题找到",
                    r["sample_title_match"]["title"],
                    " · ",
                    r["sample_title_match"]["source"],
                )
                print("按地址回读片段", r["sample_read"][0]["text"])
                print("临时目录已自动清理。")
            elif choice in ("2", "3"):
                home = setup(base) if choice == "2" else existing(base)
                if home:
                    browse(home)
            elif choice == "0" or not choice:
                break
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, sqlite3.Error) as e:
            print("无法执行", e)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        pass
