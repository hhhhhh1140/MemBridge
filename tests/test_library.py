import json
import os
from pathlib import Path
import tempfile
import unittest
import subprocess
import sys
from unittest.mock import patch
from zipfile import ZipFile

from bundle_skill import bundle, install
from membridge.library import (
    add_profile,
    active_profile,
    edit_item,
    prefs,
    profiles,
    update,
    use_skill,
    overview,
)
from membridge.samples import populate


class BridgeSkillTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.user = Path(temp.name).resolve()
        self.base = self.user / ".membridge"
        populate(self.base)
        self.h = next(iter(profiles(self.base)))
        self.project = Path(prefs(self.h)["project"])

    def test_scope(self):
        sub = self.project / "nested"
        sub.mkdir()
        with self.assertRaises(ValueError):
            use_skill(self.base, sub)
        update(self.h, skill_access="titles")
        hit = use_skill(self.base, sub, query="分镜")["results"][0]
        with self.assertRaises(ValueError):
            use_skill(self.base, self.project, uid=hit["id"])
        with self.assertRaises(ValueError):
            use_skill(self.base, self.project, body=True, query="成品")
        child = add_profile(self.base, sub, ["claude"])
        with self.assertRaises(ValueError):
            active_profile(self.base, sub)
        update(child, skill_access="read")
        self.assertEqual(active_profile(self.base, sub), (child, "read"))
        with self.assertRaises(ValueError):
            active_profile(self.base, self.user)
        update(self.h, skill_access="read")
        self.assertTrue(use_skill(self.base, self.project, uid=hit["id"])["messages"])

    def test_no_implicit_expansion(self):
        update(self.h, skill_access="read")
        self.assertEqual(add_profile(self.base, self.project, ["qwen"]), self.h)
        self.assertEqual(prefs(self.h)["skill_access"], "off")
        with self.assertRaises(ValueError):
            add_profile(self.base, self.project, ["unrecognized"])

    def test_rename_and_star(self):
        row = overview(self.h)[0][0]
        edit_item(self.h, row["id"], title="别名 123", tags=["办法", "办法", "中文"], star=False)
        update(self.h, skill_access="titles")
        data = use_skill(self.base, self.project, query="办法")["results"][0]
        self.assertEqual(data["tags"], ["办法", "中文"])
        self.assertEqual(data["title"], "别名 123")
        self.assertFalse(overview(self.h)[0][0]["star"])
        edit_item(self.h, row["id"], title="", tags=[], star=True)
        self.assertEqual(overview(self.h)[0][0]["title"], row["title"])

    def test_install_zip_and_invocation(self):
        dest = install(self.user / "tmp-skills")
        with self.assertRaises(FileExistsError):
            install(self.user / "tmp-skills")
        env = {**os.environ, "HOME": str(self.user)}
        cmd = [sys.executable, "-B", str(dest / "scripts/use.py")]

        def run(*args):
            return subprocess.run(
                cmd + list(args), cwd=self.project, env=env, capture_output=True, text=True
            )

        self.assertNotEqual(run("search").returncode, 0)
        update(self.h, skill_access="titles")
        hit = json.loads(run("search", "安全区").stdout)["results"][0]
        self.assertNotEqual(run("read", hit["id"]).returncode, 0)
        update(self.h, skill_access="read")
        self.assertIn("竖屏", run("read", hit["id"]).stdout)
        path = self.user / "upload.zip"
        bundle(path)
        with ZipFile(path) as z:
            self.assertIn("membridge/SKILL.md", z.namelist())
            self.assertFalse(any(f.endswith(("sqlite", "json", "jsonl")) for f in z.namelist()))


class ImportTests(unittest.TestCase):
    def test_inbox_and_historical_folder(self):
        from organize import organize
        from membridge.library import assign

        with tempfile.TemporaryDirectory() as d:
            p = Path(d).resolve()
            base = p / "lib"
            logs = p / "logs/projects/test"
            logs.mkdir(parents=True)
            (logs / "a.jsonl").write_text(json.dumps({"cwd": str(p / "gone"), "customTitle": "Old"}))
            (logs / "b.jsonl").write_text(json.dumps({"customTitle": "Unknown"}))
            with patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(p / "logs")}):
                result = organize(base, ["claude"])
                self.assertEqual(
                    (result["pending"], result["historical"], result["grouped"]), (1, 1, 1)
                )
                inbox = base / "sets/inbox"
                target = next(h for h in profiles(base) if h != inbox)
                uid = overview(inbox)[0][0]["id"]
                edit_item(inbox, uid, star=True, tags=["x"])
                update(target, skill_access="read")
                assign(inbox, target, uid, "claude")
                self.assertEqual(overview(inbox)[0], [])
                self.assertEqual(prefs(target)["skill_access"], "off")
                self.assertIn(uid, prefs(target)["stars"])
                self.assertEqual(len(overview(target)[0]), 2)
                again = organize(base, ["claude"])
                self.assertEqual(again["pending"], 0)
