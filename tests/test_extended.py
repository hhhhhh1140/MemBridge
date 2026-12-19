"""Synthetic, isolated session files only."""

import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from membridge.extended import messages, records


class ExtendedAdapters(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def write(self, name, *rows):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        return path

    def test_qwen_title_in_tail_and_safe_text(self):
        path = self.write(
            "projects/x/chats/q.jsonl",
            {
                "type": "user",
                "sessionId": "qid",
                "cwd": "/demo",
                "message": {"parts": [{"text": "问"}]},
            },
            {"type": "system", "subtype": "custom_title", "systemPayload": {"customTitle": "Old"}},
            {"type": "tool_result", "message": {"parts": [{"text": "x" * 150000}]}},
            {"type": "system", "subtype": "custom_title", "systemPayload": {"customTitle": "新名字"}},
            {
                "type": "assistant",
                "message": {
                    "parts": [
                        {"text": "hidden", "thought": True},
                        {"functionCall": {"name": "hidden"}},
                        {"text": "答"},
                    ]
                },
            },
        )
        self.write("projects/x/chats/archive/archived.jsonl", {"type": "user"})
        (rec,) = records("qwen", self.root)
        self.assertEqual((rec.sid, rec.project, rec.title), ("qid", "/demo", "新名字"))
        self.assertEqual(list(messages("qwen", path)), [("user", "问"), ("assistant", "答")])
        with patch("membridge.extended.unchanged", return_value=rec), patch(
            "membridge.extended.edges", side_effect=AssertionError
        ):
            self.assertEqual(list(records("qwen", self.root)), [rec])

    def test_kimi_state_changes_without_transcript_changes(self):
        self.write("kimi.json", {"work_dirs": [{"path": "/demo"}]})
        project = hashlib.md5(b"/demo", usedforsecurity=False).hexdigest()
        folder = f"sessions/{project}/kid"
        path = self.write(
            f"{folder}/context.jsonl",
            {"role": "_system_prompt", "content": "hidden"},
            {"role": "_checkpoint", "id": 1},
            {"role": "user", "content": [{"type": "text", "text": "<system>CHECKPOINT</system>"}]},
            {"role": "user", "content": "Question"},
            {"role": "tool", "content": "hidden"},
            {
                "role": "assistant",
                "content": [{"type": "think", "text": "hidden"}, {"type": "text", "text": "Answer"}],
            },
        )
        self.write(f"{folder}/state.json", {"custom_title": "Kimi"})
        (rec,) = records("kimi", self.root)
        self.assertEqual((rec.sid, rec.project, rec.title), ("kid", "/demo", "Kimi"))
        self.assertEqual(list(messages("kimi", path)), [("user", "Question"), ("assistant", "Answer")])
        self.write(f"{folder}/state.json", {"custom_title": "Renamed", "archived": True})
        (rec,) = records("kimi", self.root)
        self.assertTrue(rec.disabled)
        self.assertEqual(rec.title, "Renamed")

    def test_pi_ignores_non_message_and_non_text(self):
        path = self.write(
            "sessions/project/p.jsonl",
            {"type": "session", "id": "pid", "cwd": "/demo"},
            {"type": "session_info", "name": "Title"},
            {"type": "message", "message": {"role": "user", "content": "Question"}},
            {"type": "custom_message", "message": {"role": "assistant", "content": "hidden"}},
            {
                "type": "message",
                "message": {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "Answer"},
                        {"type": "thinking", "text": "hidden"},
                    ],
                },
            },
            {"type": "message", "message": {"role": "toolResult", "content": "hidden"}},
        )
        (rec,) = records("pi", self.root)
        self.assertEqual((rec.sid, rec.project, rec.title), ("pid", "/demo", "Title"))
        self.assertEqual(list(messages("pi", path)), [("user", "Question"), ("assistant", "Answer")])

    def test_openclaw_legacy_only(self):
        self.write(
            "agents/main/sessions/sessions.json",
            {"agent:main:main": {"sessionId": "oid", "label": "OC"}},
        )
        path = self.write(
            "agents/main/sessions/oid.jsonl",
            {"type": "session", "id": "oid", "cwd": "/demo"},
            {"type": "message", "message": {"role": "user", "content": "Question"}},
        )
        self.write("agents/main/sessions/oid.jsonl.deleted.12345", {"type": "session"})
        (rec,) = records("openclaw", self.root)
        self.assertEqual((rec.sid, rec.title), ("oid", "OC"))
        self.assertEqual(list(messages("openclaw", path)), [("user", "Question")])
        self.write("agents/main/agent/openclaw-agent.sqlite")
        self.assertEqual(list(records("openclaw", self.root)), [])

    def test_title_does_not_fall_back_to_prompt_or_follow_symlinks(self):
        path = self.write(
            "sessions/x/one.jsonl",
            {"type": "message", "message": {"role": "user", "content": "hidden"}},
        )
        path.with_name("linked.jsonl").symlink_to(path)
        (rec,) = records("pi", self.root)
        self.assertEqual((rec.sid, rec.title, rec.project), ("one", "", ""))

    def test_gemini_patches_rewind_and_project(self):
        self.write("projects.json", {"projects": {"/demo": "demo-1"}})
        path = self.write(
            "tmp/demo-1/chats/session-2026.jsonl",
            {"sessionId": "gid", "kind": "main", "projectHash": "unrelated"},
            {"$set": {"summary": "Gemini title", "directories": ["/wrong"]}},
            {"type": "user", "id": "u", "content": "hidden", "displayContent": [{"text": "Question"}]},
            {"type": "gemini", "id": "a", "content": "pre-patch", "thoughts": ["hidden"]},
            {
                "$patch": {
                    "id": "a",
                    "content": [{"text": "Answer"}, {"text": "hidden", "thought": True}],
                }
            },
            {"id": "skip", "type": "info", "content": "hidden"},
            {"id": "b", "type": "user", "content": "withdrawn"},
            {"$rewindTo": "b"},
        )
        (rec,) = records("gemini", self.root)
        self.assertEqual((rec.sid, rec.project, rec.title), ("gid", "/demo", "Gemini title"))
        self.assertEqual(
            list(messages("gemini", path)), [("user", "Question"), ("assistant", "Answer")]
        )
        self.write("projects.json", {"projects": {"/new": "demo-1"}})
        (rec,) = records("gemini", self.root)
        self.assertEqual(rec.project, "/new")

    def test_codebuddy_custom_title_and_message_envelope(self):
        path = self.write(
            "projects/project/cid.jsonl",
            {"type": "custom-title", "customTitle": "Custom", "sessionId": "cid", "cwd": "/demo"},
            {"type": "ai-title", "aiTitle": "Generated"},
            {
                "type": "message",
                "role": "user",
                "content": [
                    {
                        "type": "input_text",
                        "text": "<user-context>x</user-context><user_query>问</user_query>",
                    }
                ],
            },
            {
                "type": "message",
                "role": "user",
                "content": [
                    {"type": "input_text", "text": "<teammate-message>hidden</teammate-message>"}
                ],
            },
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "答"}],
            },
            {"type": "reasoning", "rawContent": "hidden"},
        )
        (rec,) = records("codebuddy", self.root)
        self.assertEqual((rec.sid, rec.project, rec.title), ("cid", "/demo", "Custom"))
        self.assertEqual(list(messages("codebuddy", path)), [("user", "问"), ("assistant", "答")])
