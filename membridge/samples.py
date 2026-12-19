"""Sandbox fixtures for the interactive, disposable example workspace."""
import json
import os
import time
from .catalog import pointer
from .library import update, write_config

EXAMPLE = [
    (
        "产品发布短片",
        [
            (
                "claude",
                "分镜脚本与转场节奏",
                "分镜,待确认",
                "开场的三秒有点慢。先看到成品，再切回编辑界面，节奏会不会更好？",
                "可以让成品先出现一秒，保留环境音。第二秒切回时间轴，观众会更容易看懂接下来的操作。",
                "好，保留最后的品牌页。整理一下目前定下来的节奏。",
                "开场 0–3 秒先展示成品，用一次硬切带出编辑界面。\n\n中段 3–18 秒只保留选中、修改、预览三个动作，字幕跟着操作出现。\n\n结尾 18–22 秒沿用原来的品牌页。下一步先试剪开场，确认音乐重拍的位置。",
            ),
            ("codex", "HyperFrames 字幕安全区", "排版", "竖屏字幕离底边多远？", "先预留底部五分之一，再用实际发布页复核遮挡。"),
            ("antigravity", "镜头 04 · 素材替换与对齐", "剪辑", "替换第四个镜头时保持总时长。", "只调整入点和出点，先预览转场前后各一秒。"),
            ("dsh", "背景音乐与旁白的音量平衡", "声音", "第二段能听清旁白吗？", "需要先听成片。建议对比原声与音乐降低 3 dB 的版本。"),
            ("claude", "发布文案的三个版本", "文案", "给产品短片起一个简单的标题。", "三步做出第一条产品短片。"),
            ("codex", "横版与竖版导出参数", "导出", "导出两个比例的预览文件。", "先确认 16:9 和 9:16 两套布局的字幕位置。"),
        ],
    ),
    (
        "MemBridge 开发",
        [
            ("codex", "按需读取会话的实现", "开发", "索引需要存什么？", "保留来源、标题、项目和引用，查看时再回到日志。"),
            ("dsh", "压缩日志的增量更新", "研究", "如何减少解压？", "记录未变时复用上次结果。"),
            ("antigravity", "项目目录的交互细节", "设计", "项目切换时清空上次阅读内容。", "选中会话后再读取原文。"),
        ],
    ),
    (
        "阅读与研究",
        [
            ("claude", "长上下文与检索的取舍", "笔记", "读论文时如何留出处？", "记录作者、版本、页码和原文引用。"),
            ("codex", "笔记整理与引用检查", "笔记", "把存疑的引用标出来。", "可以先按原文链接检查标题。"),
        ],
    ),
    (
        "设计灵感库",
        [
            ("antigravity", "工作台的间距与层级", "设计", "列宽如何分配？", "让阅读区占去剩余空间。"),
            ("claude", "品牌色与图标草稿", "品牌", "选一个主色。", "靛蓝配中性灰。"),
        ],
    ),
]


def populate(base):
    for group, (name, rows) in enumerate(EXAMPLE):
        home = base / "sets" / str(group)
        project = base / "projects" / name
        project.mkdir(parents=True)
        sources = {s: str(base / "logs" / str(group) / s) for s in dict.fromkeys(r[0] for r in rows)}
        write_config(home, project, list(sources))
        tags, stars = {}, []
        for j, (s, title, tag, *texts) in enumerate(rows):
            sid = f"sample-{group}-{j}"
            root = base / "logs" / str(group) / s
            roles = [("assistant" if k % 2 else "user", t) for k, t in enumerate(texts)]
            if s == "codex":
                path = root / "sessions/2026/01/01" / (sid + ".jsonl")
                root.mkdir(parents=True, exist_ok=True)
                with (root / "session_index.jsonl").open("a") as stream:
                    print(json.dumps({"id": sid, "thread_name": title}), file=stream)
                data = [{"type": "session_meta", "payload": {"cwd": str(project), "id": sid}}] + [
                    {
                        "type": "event_msg",
                        "payload": {
                            "type": ("agent_message" if r == "assistant" else "user_message"),
                            "message": t,
                        },
                    }
                    for r, t in roles
                ]
            elif s == "claude":
                path = root / "projects/samples" / (sid + ".jsonl")
                data = [{"cwd": str(project), "customTitle": title}] + [
                    {"type": r, "message": {"content": t}} for r, t in roles
                ]
            elif s == "antigravity":
                path = root / "brain" / sid / ".system_generated/logs/transcript.jsonl"
                meta = root / "cache/conversation_metadata.json"
                meta.parent.mkdir(parents=True, exist_ok=True)
                meta.write_text(
                    json.dumps(
                        {
                            "conversations": {
                                sid: {"summary": {"Title": title, "WorkspaceURIs": [project.as_uri()]}}
                            }
                        }
                    )
                )
                data = [
                    {
                        "type": "USER_INPUT" if r == "user" else "PLANNER_RESPONSE",
                        "source": "USER_EXPLICIT" if r == "user" else "MODEL",
                        "content": t,
                    }
                    for r, t in roles
                ]
            else:
                path = root / "sessions/samples" / sid / "session.v4.jsonl"
                data = [
                    {"type": "session", "id": sid, "cwd": str(project)},
                    {"type": "session/title", "data": {"title": title}},
                ] + [
                    {
                        "type": r + "/message",
                        "data": {
                            "role": r,
                            "source": {"kind": "user" if r == "user" else "model"},
                            "content": [{"type": "text", "text": t}],
                        },
                    }
                    for r, t in roles
                ]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("".join(json.dumps(line) + "\n" for line in data), encoding="utf8")
            stamp = time.time() - [180, 2520, 7700, 96000, 125000, 255000][j] - group * 49000
            os.utime(path, (stamp, stamp))
            uid = pointer(s, sid, path, root)
            tags[uid] = tag.split(",")
            if j == 0 and group != 3:
                stars.append(uid)
        update(home, display_name=name, sources=sources, stars=stars, tags=tags)
