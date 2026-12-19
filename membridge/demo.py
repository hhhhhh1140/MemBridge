"""Reproducible local benchmark. No native client folders are opened."""
import json
import tempfile
from contextlib import closing
from pathlib import Path

from .catalog import Catalog


def demo(count=3):
    with tempfile.TemporaryDirectory() as t:
        d = Path(t).resolve()
        project = d / "示例项目"
        project.mkdir()
        demo_roots = {k: str(d / k) for k in ("codex", "claude", "dsh")}
        (d / "config.json").write_text(json.dumps({"sources": demo_roots, "project": str(project)}))
        total_bytes = 0
        for i in range(count):
            sid = str(i)
            text = "模拟正文 BODYSENTINEL " + "x" * 32768 + " 新的备选方案已经确定，下一步请验证纸鹤。"
            title = f"跨端接力 · 第 {i+1} 次"
            if i % 3 == 0:
                p = d / "codex/sessions/2026/01/01" / f"{sid}.jsonl"
                (d / "codex").mkdir(exist_ok=True)
                with (d / "codex/session_index.jsonl").open("a") as index:
                    print(json.dumps({"id": sid, "thread_name": title}), file=index)
                rows = [
                    {"type": "session_meta", "payload": {"id": sid, "cwd": str(project)}},
                    {"type": "event_msg", "payload": {"type": "user_message", "message": text}},
                ]
            elif i % 3 == 1:
                p = d / "claude/projects/demo" / f"{sid}.jsonl"
                rows = [
                    {"type": "custom-title", "customTitle": title},
                    {"type": "user", "cwd": str(project), "message": {"content": text}},
                ]
            else:
                p = d / "dsh/sessions/demo" / sid / "session.v4.jsonl"
                rows = [
                    {"type": "session", "version": 4, "id": sid, "cwd": str(project)},
                    {"type": "session/title", "data": {"title": title}},
                    {
                        "type": "user/message",
                        "data": {
                            "role": "user",
                            "source": {"kind": "user"},
                            "content": [{"type": "text", "text": text}],
                        },
                    },
                ]
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(
                "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf8"
            )
            total_bytes += p.stat().st_size
        with closing(Catalog(d)) as cat:
            cold = cat.refresh()
            warm = cat.refresh()
            if (
                sum(cold["counts"].values()) != count
                or warm["updated"]
                or b"BODYSENTINEL" in cat.file.read_bytes()
            ):
                raise RuntimeError("合成会话自检未通过")
            hit = cat.search("接力", limit=1)["results"][0]
            excerpt = cat.read(hit["id"], budget=20)["messages"]
            return {
                "synthetic": True,
                "source_bytes": total_bytes,
                "cold": cold,
                "warm": warm,
                "sample_title_match": hit,
                "sample_read": excerpt,
            }
