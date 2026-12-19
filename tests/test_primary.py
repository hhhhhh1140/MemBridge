"""Synthetic transcripts only. No harness or user home is needed."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from membridge.common import scanning
from membridge.primary import messages, records


def write(path, *rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


class PrimaryTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.project = str(self.root / "项目 A")

    def test_codex_metadata_without_transcript_scan(self):
        file = write(
            self.root / "sessions/2026/10/14/rollout-sid.jsonl",
            {"type": "event_msg", "payload": {"type": "user_message", "message": "secret"}},
        )
        with closing(sqlite3.connect(self.root / "state_5.sqlite")) as con:
            con.execute(
                "CREATE TABLE threads(id, name, title, cwd, rollout_path, archived, agent_role)"
            )
            con.execute(
                "INSERT INTO threads VALUES ('sid', 'old', 'secret', ?, ?, 0, NULL)",
                (self.project, str(file)),
            )
            con.commit()
        index = write(
            self.root / "session_index.jsonl",
            {"id": "sid", "thread_name": "old"},
            {"id": "sid", "thread_name": "新标题"},
        )
        with patch(
            "membridge.primary.edges", side_effect=AssertionError("unexpected transcript scan")
        ):
            (row,) = records("codex", self.root)
            self.assertEqual((row.sid, row.title, row.project), ("sid", "新标题", self.project))
            write(index, {"id": "sid", "thread_name": "Renamed"})
            (row,) = records("codex", self.root)
            self.assertEqual(row.title, "Renamed")

    def test_codex_subagent_and_duplicate_streams(self):
        file = write(
            self.root / "sessions/2026/10/14/rollout-child.jsonl",
            {
                "type": "session_meta",
                "payload": {"id": "child", "cwd": self.project, "source": {"subagent": {}}},
            },
            {
                "type": "response_item",
                "payload": {
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_text", "text": "hi"}],
                },
            },
            {"type": "event_msg", "payload": {"type": "user_message", "message": "hi"}},
            {"type": "event_msg", "payload": {"type": "agent_reasoning", "message": "skip"}},
            {"type": "event_msg", "payload": {"type": "agent_message", "message": "hello"}},
        )
        (row,) = records("codex", self.root)
        self.assertTrue(row.disabled)
        self.assertEqual(row.title, "")
        self.assertEqual(list(messages("codex", file)), [("user", "hi"), ("assistant", "hello")])

    def test_legacy_rollout(self):
        file = write(
            self.root / "sessions/2026/10/14/rollout-old.jsonl",
            {
                "type": "response_item",
                "payload": {"type": "message", "role": "developer", "content": "not displayable"},
            },
            {
                "type": "response_item",
                "payload": {
                    "type": "message",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": "ok"}],
                },
            },
        )
        self.assertEqual(list(messages("codex", file)), [("assistant", "ok")])

    def test_claude_titles_blocks_and_cache(self):
        file = write(
            self.root / "projects/encoded/test.jsonl",
            {"type": "user", "cwd": self.project, "message": {"content": "hi"}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "content": "skip"}]}},
            {"type": "user", "isMeta": True, "message": {"content": "skip"}},
            {
                "type": "assistant",
                "message": {
                    "content": [
                        {"type": "thinking", "thinking": "skip"},
                        {"type": "text", "text": "hello"},
                    ]
                },
            },
            {"type": "custom-title", "customTitle": "Custom"},
            {"type": "ai-title", "aiTitle": "Generated"},
        )
        (row,) = records("claude", self.root)
        self.assertEqual((row.title, row.project), ("Custom", self.project))
        self.assertEqual(list(messages("claude", file)), [("user", "hi"), ("assistant", "hello")])
        st = file.stat()
        cache = {str(file): (st.st_mtime_ns, st.st_size, st.st_ino, row)}
        with scanning(self.root, cache), patch("membridge.primary.edges", side_effect=AssertionError):
            self.assertEqual(list(records("claude", self.root)), [row])

    def test_claude_index_and_multiple_workspaces(self):
        file = write(self.root / "projects/encoded/test.jsonl", {"cwd": "/different"})
        write(
            file.parent / "sessions-index.json",
            {
                "entries": [
                    {"sessionId": "test", "projectPath": self.project, "customTitle": "Index title"}
                ]
            },
        )
        (row,) = records("claude", self.root)
        self.assertEqual(row.title, "Index title")
        self.assertTrue(row.disabled)

    def test_antigravity_metadata_workspace_and_transcript(self):
        file = write(
            self.root / "brain/test/.system_generated/logs/transcript.jsonl",
            {
                "type": "USER_INPUT",
                "source": "USER_EXPLICIT",
                "content": "<USER_REQUEST>问</USER_REQUEST><ADDITIONAL_METADATA>secret",
            },
            {"type": "PLANNER_RESPONSE", "source": "MODEL", "content": "答", "thinking": "skip"},
            {"type": "GENERIC", "source": "MODEL", "content": "skip"},
        )
        write(file.with_name("transcript_full.jsonl"), {"content": "ignore duplicate"})
        with closing(sqlite3.connect(self.root / "conversation_summaries.db")) as con:
            con.execute("CREATE TABLE conversation_summaries(conversation_id, workspace_uris, title)")
            con.execute(
                "INSERT INTO conversation_summaries VALUES ('test', ?, 'Title')",
                (json.dumps([Path(self.project).as_uri()]),),
            )
            con.commit()
            (row,) = records("antigravity", self.root)
            self.assertEqual((row.title, row.project, row.path), ("Title", self.project, file))
            self.assertFalse(row.disabled)
            self.assertEqual(list(messages("antigravity", file)), [("user", "问"), ("assistant", "答")])
            con.execute(
                "UPDATE conversation_summaries SET workspace_uris = ?", ('["file:///a","file:///b"]',)
            )
            con.commit()
            (row,) = records("antigravity", self.root)
            self.assertTrue(row.disabled)

    def test_antigravity_cli_cache(self):
        path = write(
            self.root / "brain/test/.system_generated/logs/transcript_full.jsonl",
            {"source": "MODEL", "type": "PLANNER_RESPONSE", "content": "ignore"},
        )
        write(
            self.root / "cache/conversation_metadata.json",
            {
                "conversations": {
                    "test": {
                        "summary": {
                            "Title": "CLI title",
                            "WorkspaceURIs": [Path(self.project).as_uri()],
                        }
                    }
                }
            },
        )
        (row,) = records("antigravity", self.root)
        self.assertEqual((row.title, row.project, row.path), ("CLI title", self.project, path))


if __name__ == "__main__":
    unittest.main()
