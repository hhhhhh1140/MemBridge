"""End-to-end tests with invented transcripts. No client or network required."""
from __future__ import annotations
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from membridge.catalog import Catalog, scrub
from membridge.server import MODERN, PREFIX, respond

SCRIPT = Path(__file__).resolve().parents[1] / "bridge.py"


def write(p, *rows):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf8")


def request(method, **data):
    return {"jsonrpc": "2.0", "id": 1, "method": method, "params": data}


class IntegrationTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.d = Path(temp.name).resolve()
        self.project = self.d / "group one/相同项目名"
        self.project.mkdir(parents=True)
        self.other = self.d / "group two/相同项目名"
        self.other.mkdir(parents=True)
        self.home = self.d / "profile"
        self.config = self.home / "config.json"
        self.origin = self.d / "claude/projects/demo/1.jsonl"
        self.unknown = self.origin.with_name("3.jsonl")
        self.config_data = {
            "project": str(self.project),
            "sources": {"claude": str(self.d / "claude")},
        }
        write(self.config, self.config_data)
        write(
            self.origin,
            {"cwd": str(self.project), "customTitle": "我的简历"},
            {"type": "user", "message": {"content": "金丝雀 DO_NOT_STORE"}},
            {"type": "assistant", "message": {"content": "ok"}},
        )
        write(
            self.origin.with_name("2.jsonl"),
            {"cwd": str(self.other), "customTitle": "Private"},
            {"type": "user", "message": {"content": "FORBIDDEN"}},
        )
        write(
            self.unknown,
            {"customTitle": "Unassigned"},
            {"type": "user", "message": {"content": "UNKNOWN"}},
        )

    def test_catalog_no_body_and_strict_scope(self):
        with closing(Catalog(self.home)) as cat:
            r = cat.search("简历")
            self.assertEqual(len(r["results"]), 1)
            self.assertEqual(len(cat.pending), 1)
            self.assertNotIn("unassigned", r)
            uid = r["results"][0]["id"]
            self.assertEqual(cat.search("金丝雀")["results"], [])
            self.assertIn("DO_NOT_STORE", cat.search("金丝雀", body=True)["results"][0]["snippet"])
            self.assertEqual(cat.search("FORBIDDEN", body=True)["results"], [])
            self.assertEqual(cat.read(uid, budget=2)["messages"][0]["text"], "ok")
            first = cat.read(uid, start=1, limit=1, budget=3)["messages"][0]
            self.assertEqual(first["text"], "金丝雀")
            self.assertTrue(first["truncated"])
            self.assertEqual(cat.refresh()["updated"], 0)
        for s in (b"DO_NOT_STORE", b"FORBIDDEN", b"Unassigned", b"Private"):
            self.assertNotIn(s, (self.home / "links.sqlite").read_bytes())

    def test_update_delete_truncation(self):
        with closing(Catalog(self.home)) as cat:
            key = cat.search()["results"][0]["id"]
            with self.origin.open("a") as f:
                f.write(
                    '{"customTitle":"new"}\n{"type":"assistant","message":{"content":"new msg"}}\n{"type":'
                )
            (hit,) = cat.search("new")["results"]
            self.assertEqual(hit["id"], key)
            self.assertEqual(cat.read(key)["messages"][-1]["text"], "new msg")
            write(self.origin, {"cwd": str(self.other), "customTitle": "Moved"})
            self.assertEqual(cat.refresh()["removed"], 1)
            with self.assertRaises(ValueError):
                cat.read(key)
            write(self.origin, {"cwd": str(self.project)})
            self.assertEqual(cat.refresh()["updated"], 1)
            self.origin.unlink()
            with self.assertRaises(ValueError):
                cat.read(key)

    def test_pending_explicit_and_revoke(self):
        with closing(Catalog(self.home)) as cat:
            cat.refresh()
            key = cat.pending[0]["id"]
            with self.assertRaises(ValueError):
                cat.read(key)
        write(self.config, dict(self.config_data, include_unassigned=[key], titles={key: "别名"}))
        with closing(Catalog(self.home)) as cat:
            self.assertEqual(cat.search("别名")["results"][0]["id"], key)
        write(self.config, dict(self.config_data, include_unassigned=[key], exclude=[key]))
        with closing(Catalog(self.home)) as cat:
            with self.assertRaises(ValueError):
                cat.read(key)

    def test_symlink_escape(self):
        self.origin.unlink()
        self.origin.symlink_to(self.origin.with_name("2.jsonl"))
        target = self.d / "outside/file.jsonl"
        write(target, {"cwd": str(self.project), "customTitle": "Escaped"})
        (self.origin.parent.parent / "via").symlink_to(target.parent, target_is_directory=True)
        with closing(Catalog(self.home)) as cat:
            self.assertEqual(cat.search()["results"], [])

    def test_paging(self):
        for i in range(15):
            write(
                self.origin.with_name(f"extra{i}.jsonl"),
                {"cwd": str(self.project), "customTitle": "简历"},
                {"type": "user", "message": {"content": "金丝雀"}},
            )
        with closing(Catalog(self.home)) as cat:
            first = cat.search("金丝雀", body=True, limit=20)
            self.assertEqual(first["next_offset"], 12)
            second = cat.search("金丝雀", body=True, offset=first["next_offset"])
            self.assertEqual(len(second["results"]), 4)
            self.assertIsNone(second["next_offset"])

    def test_redaction(self):
        clean = scrub(
            "token=abcd1234567\nBearer 9876543210\npassword: hidden\nsk-abcdef0123456789\n"
            "-----BEGIN PRIVATE KEY-----\nprivate\n-----END PRIVATE KEY-----"
        )
        for term in ("0123456789", "private", "abcd123", "hidden", "9876543210"):
            self.assertNotIn(term, clean)

    def test_mcp_permissions_and_input(self):
        def call(name, a, allow=False):
            return respond(self.home, allow, request("tools/call", name=name, arguments=a))

        with patch("membridge.primary.messages", side_effect=AssertionError("No reads")):
            titles = call("search_history", {})
            uid = json.loads(titles["result"]["content"][0]["text"])["results"][0]["id"]
            self.assertIn("error", call("read_history", {"id": uid}))
            self.assertIn("error", call("search_history", {"body": True}))
            self.assertIn("error", call("search_history", {"project": str(self.other)}, True))
            self.assertIn("error", call("search_history", {"offset": True}, True))
            self.assertIn("error", call("read_history", {"id": uid, "budget": 8000}, True))
        self.assertTrue(call("read_history", {"id": "../../passwd"}, True)["result"]["isError"])
        self.assertIn("DO_NOT_STORE", str(call("read_history", {"id": uid}, True)))
        write(self.config, dict(self.config_data, exclude=[uid]))
        self.assertTrue(call("read_history", {"id": uid}, True)["result"]["isError"])

    def test_mcp_process(self):
        cmd = [sys.executable, "-B", str(SCRIPT), "--home", str(self.home), "serve", "--allow-read"]
        meta = {
            PREFIX + "protocolVersion": MODERN,
            PREFIX + "clientInfo": {"name": "demo", "version": "1"},
            PREFIX + "clientCapabilities": {},
        }
        data = [
            request("initialize", protocolVersion="2025-11-25"),
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            request("tools/list"),
            request("tools/call", name="search_history", arguments={"query": "简历"}),
            request("server/discover", _meta=meta),
            request("tools/list", _meta=meta),
        ]
        raw = "".join(json.dumps(x) + "\n" for x in data)
        proc = subprocess.run(
            cmd, cwd=self.d, input=raw, text=True, capture_output=True, timeout=8, check=True
        )
        self.assertFalse(proc.stderr)
        response = [json.loads(line)["result"] for line in proc.stdout.splitlines()]
        self.assertEqual(len(response), 5)
        self.assertEqual(len(response[1]["tools"]), 2)
        self.assertIn("我的简历", str(response[2]))
        self.assertNotIn("DO_NOT_STORE", str(response[2]))
        self.assertIn(MODERN, response[3]["supportedVersions"])
        self.assertEqual(response[4]["resultType"], "complete")
        for item in response[3:]:
            self.assertEqual((item["ttlMs"], item["cacheScope"]), (0, "private"))
        self.assertNotIn("ttlMs", response[1])

    def test_cli_project_discovery_no_implicit_index(self):
        cmd = [sys.executable, "-B", str(SCRIPT), "--home", str(self.d / "empty")]
        env = {**os.environ, "CLAUDE_CONFIG_DIR": str(self.d / "claude")}
        out = subprocess.check_output(cmd + ["projects", "--sources", "claude"], env=env)
        self.assertEqual(len(json.loads(out)["projects"]), 2)
        self.assertFalse((self.d / "empty").exists())
        subprocess.check_output(
            cmd + ["init", "--project", str(self.project), "--sources", "claude"], env=env
        )
        self.assertFalse((self.d / "empty/links.sqlite").exists())
        self.assertNotEqual(
            subprocess.run(
                cmd + ["init", "--project", str(self.other), "--sources", "claude"],
                env=env,
                capture_output=True,
            ).returncode,
            0,
        )
        self.assertEqual(
            len(json.loads(subprocess.check_output(cmd + ["search"], env=env))["results"]), 1
        )
