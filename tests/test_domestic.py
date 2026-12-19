"""Synthetic sessions only. Do not access the user's home directory."""
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from membridge.domestic import messages, records

try:
    import zstandard
except ImportError:
    zstandard = None


def log(*events):
    return "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events).encode()


def dsh_msg(role, source, text):
    data = {
        "role": role,
        "source": {"kind": source},
        "content": [{"type": "reasoning", "text": "hidden"}, {"type": "text", "text": text}],
    }
    if role == "assistant":
        data = {"message": data, "stream": [{"text": "hidden"}]}
    return {"type": role + "/message", "data": data}


class DomesticTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cwd = str(self.root / "项目")
        self.header = {"type": "session", "id": "session-a", "cwd": self.cwd, "version": 4}
        self.dsh_dir = self.root / "sessions/--workspace--/session-a"
        self.dsh_dir.mkdir(parents=True)
        self.wb_dir = self.root / "projects/encoded"
        self.wb_dir.mkdir(parents=True)
        env = patch.dict(os.environ, {"MEMBRIDGE_WORKBUDDY_USER_ID": ""})
        env.start()
        self.addCleanup(env.stop)

    def test_dsh_read_and_version(self):
        (self.dsh_dir / "session.v3.jsonl").write_bytes(log(self.header))
        path = self.dsh_dir / "session.v4.jsonl"
        path.write_bytes(
            log(
                self.header,
                dsh_msg("user", "injection", "system"),
                dsh_msg("user", "user", "问题"),
                {"type": "session/title", "data": {"title": "标题"}},
                {"type": "assistant/chunk", "data": "stream"},
                dsh_msg("assistant", "model", "答复"),
                {"type": "session/title", "data": {"title": "改名", "source": {"kind": "user"}}},
            )
        )
        (item,) = records("dsh", self.root)
        self.assertEqual(
            (item.path, item.sid, item.title, item.project), (path, "session-a", "改名", self.cwd)
        )
        self.assertEqual(list(messages("dsh", path)), [("user", "问题"), ("assistant", "答复")])
        with patch("membridge.domestic.unchanged", return_value=item), patch(
            "membridge.domestic.lines", side_effect=AssertionError("unexpected read")
        ):
            self.assertEqual(list(records("dsh", self.root)), [item])

    def test_dsh_title_privacy_and_subagents(self):
        path = self.dsh_dir / "session.jsonl"
        path.write_bytes(
            log(
                self.header,
                dsh_msg("user", "user", "private"),
                {
                    "type": "session/title",
                    "data": {"title": "private", "source": {"kind": "fallback"}},
                },
            )
        )
        self.assertFalse(next(records("dsh", self.root)).title)
        path.write_bytes(log(dict(self.header, origin="subagent")))
        self.assertTrue(next(records("dsh", self.root)).disabled)

    def test_plain_dsh_tail_rename_and_links(self):
        path = self.dsh_dir / "session.v4.jsonl"
        path.write_bytes(
            log(
                self.header,
                {"type": "tool/result", "data": "x" * 160000},
                {"type": "session/title", "data": {"title": "last"}},
            )
        )
        (self.dsh_dir / "session.v5.jsonl").symlink_to(path)
        (self.dsh_dir.parent / "alias").symlink_to(self.dsh_dir, target_is_directory=True)
        (record,) = records("dsh", self.root)
        self.assertEqual((record.title, record.path), ("last", path))

    @unittest.skipIf(zstandard is None, "optional zstandard")
    def test_dsh_zstd_frames(self):
        path = self.dsh_dir / "session.v4.jsonl.zstd"
        z = zstandard.ZstdCompressor()
        path.write_bytes(
            z.compress(log(self.header))
            + z.compress(
                log(
                    {"type": "session/title", "data": {"title": "压缩会话"}},
                    dsh_msg("user", "user", "hello"),
                )
            )
        )
        self.assertEqual(next(records("dsh", self.root)).title, "压缩会话")
        self.assertEqual(list(messages("dsh", path)), [("user", "hello")])

    @unittest.skipIf(zstandard is None, "optional zstandard")
    def test_dsh_bounded_tail_and_corrupted_checksum(self):
        path = self.dsh_dir / "session.v4.jsonl.zstd"
        z = zstandard.ZstdCompressor(write_checksum=True)
        title = {"type": "session/title", "data": {"title": "latest"}}
        start = z.compress(log(self.header)) + z.compress(
            log({"type": "tool/result", "data": "x" * 500000})
        )
        tail = z.compress(log(title))
        path.write_bytes(start + tail)
        self.assertEqual(next(records("dsh", self.root)).title, "latest")
        for broken in (
            tail[:-1],
            tail[:-1] + bytes([tail[-1] ^ 1]),
            zstandard.ZstdCompressor().compress(log(title)),
        ):
            path.write_bytes(start + broken)
            self.assertFalse(next(records("dsh", self.root)).title)

    def _wb(self):
        con = sqlite3.connect(self.root / "workbuddy.db")
        self.addCleanup(con.close)
        con.execute("CREATE TABLE sessions(id, cwd, user_id, title, custom_title, deleted_at)")
        con.executemany(
            "INSERT INTO sessions VALUES (?,?,?,?,?,?)",
            [
                ("one", self.cwd, "A", "title", "custom", None),
                ("two", self.cwd, "A", "deleted", "", 1),
            ],
        )
        con.commit()
        for name in ["one", "two", "orphan"]:
            (self.wb_dir / (name + ".jsonl")).write_bytes(log({"type": "message"}))
        return con

    def test_workbuddy_scope_and_updated_title(self):
        con = self._wb()
        (item,) = records("workbuddy", self.root)
        self.assertEqual((item.sid, item.title, item.project), ("one", "custom", self.cwd))
        con.execute("UPDATE sessions SET custom_title='' WHERE id='one'")
        con.commit()
        self.assertEqual(next(records("workbuddy", self.root)).title, "title")
        con.execute("INSERT INTO sessions VALUES ('other',?,'B','title',NULL,NULL)", (self.cwd,))
        con.commit()
        (self.wb_dir / "other.jsonl").touch()
        self.assertEqual(list(records("workbuddy", self.root)), [])
        os.environ["MEMBRIDGE_WORKBUDDY_USER_ID"] = "B"
        self.assertEqual([row.sid for row in records("workbuddy", self.root)], ["other"])

    def test_workbuddy_visible_only(self):
        path = self.wb_dir / "one.jsonl"
        path.write_bytes(
            log(
                {
                    "type": "message",
                    "role": "user",
                    "content": [
                        {
                            "type": "input_text",
                            "text": "<system-reminder>hidden</system-reminder><user_query>问题</user_query>",
                        }
                    ],
                },
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [
                        {"type": "reasoning", "text": "hidden"},
                        {"type": "output_text", "text": "回答"},
                    ],
                },
                {"type": "reasoning", "text": "hidden"},
                {
                    "type": "message",
                    "role": "user",
                    "sessionId": "other",
                    "content": [{"type": "input_text", "text": "mismatch"}],
                },
            )
        )
        self.assertEqual(list(messages("workbuddy", path)), [("user", "问题"), ("assistant", "回答")])
        # A leftover transcript without a native catalogue is not authorized.
        self.assertEqual(list(records("workbuddy", self.root)), [])

    def test_workbuddy_deleted_and_invalid_catalogue(self):
        con = self._wb()
        con.execute("UPDATE sessions SET deleted_at=1")
        con.commit()
        self.assertEqual(list(records("workbuddy", self.root)), [])
        con.execute("DROP TABLE sessions")
        con.commit()
        self.assertEqual(list(records("workbuddy", self.root)), [])


if __name__ == "__main__":
    unittest.main()
