import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parent.parent


class TestConsole(unittest.TestCase):
    def test_wizard(self):
        with tempfile.TemporaryDirectory() as temp:
            # Isolate even the set of discovered sources from real installations.
            root = Path(temp).resolve()
            log = root / ".claude/projects/myapp/demo.jsonl"
            log.parent.mkdir(parents=True)
            log.write_text(
                json.dumps(
                    {
                        "cwd": str(root),
                        "customTitle": "交接演示",
                        "type": "user",
                        "message": {"content": "KNOWN_BODY"},
                    }
                )
                + "\n",
                encoding="utf8",
            )
            env = {"HOME": str(root), "PATH": os.environ.get("PATH", ""), "PYTHONUTF8": "1"}

            def interact(data):
                return subprocess.run(
                    [sys.executable, "-B", str(APP / "launch.py")],
                    input=data,
                    cwd=root,
                    text=True,
                    capture_output=True,
                    check=True,
                    env=env,
                    timeout=8,
                ).stdout

            initial = interact("2\n1\n1\n交接\n\n/配置\n1\n/返回\n0\n")
            self.assertIn("交接演示", initial)
            self.assertIn("[mcp_servers.membridge]", initial)
            self.assertNotIn("--allow-read", initial)
            self.assertNotIn("KNOWN_BODY", initial)
            self.assertTrue(log.is_file())
            again = interact("3\n1\n交接\n1\n/配置\n2\n/返回\n0\n")
            self.assertIn("KNOWN_BODY", again)
            self.assertIn("--allow-read", again)
            (index,) = (root / ".membridge/sets").glob("*/links.sqlite")
            self.assertNotIn(b"KNOWN_BODY", index.read_bytes())
