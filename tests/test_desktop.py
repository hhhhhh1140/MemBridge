import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
import importlib.util

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if importlib.util.find_spec("PyQt5"):
    import desktop as ui
else:
    ui = None


@unittest.skipIf(ui is None, "Optional PyQt5")
class DesktopTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ui.QApplication.instance() or ui.application()

    def settle(self):
        until = time.monotonic() + 6
        while time.monotonic() < until:
            self.app.processEvents()
            if not self.w.busy and not self.w.job.isRunning():
                return
            time.sleep(0.01)
        self.fail("Worker stalled")

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.base = Path(t.name).resolve()
        self.w = ui.Window(self.base)
        self.w.show()
        self.settle()
        self.addCleanup(self.w.close)

    def test_browse(self):
        self.assertTrue(self.w.preview)
        self.assertEqual(len(self.w.rows), 13)
        self.assertEqual(len(self.w.part["messages"]), 4)
        self.w.star()
        self.assertFalse(self.w.current["star"])
        self.w.nav.setCurrentRow(1)
        self.assertEqual(len(self.w.scope()), 2)
        self.w.nav.setCurrentRow(0)
        self.w.search.setText("字幕")
        self.assertEqual(self.w.list.count(), 2)
        self.w.list.setCurrentRow(1)
        self.settle()
        self.assertEqual(self.w.current["source"], "codex")
        self.w.copy_ref()
        self.assertIn(self.w.current["id"], self.app.clipboard().text())
        self.assertNotIn("竖屏字幕", self.app.clipboard().text())
        self.w.source.setCurrentIndex(self.w.source.findData("claude"))
        self.assertIsNone(self.w.current)
        self.assertFalse(self.w.handoff.isEnabled())

    def test_import_and_connect(self):
        origin = next(iter(self.w.cfg.values()))
        with patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": origin["sources"]["claude"]}):
            sheet = ui.ImportSheet(self.w)
            sheet.flags["claude"].setChecked(True)
            sheet.discover()
            self.assertTrue(sheet.jobs.wait(3000))
            self.app.processEvents()
            self.assertEqual(sheet.items.count(), 1)
            sheet.items.item(0).setCheckState(ui.Qt.Checked)
            sheet.commit()
            home = sheet.added[0]
            self.w.base = self.base
            self.w.preview = False
            self.w.load(home)
            self.settle()
            self.assertEqual(len(self.w.rows), 2)
            self.assertIsNone(self.w.current)
            dialog = ui.ConnectSheet(self.w, home)
            for i in range(3):
                dialog.client.setCurrentIndex(i)
                self.assertIn("bridge.py", dialog.output.toPlainText())
                self.assertNotIn("--allow-read", dialog.output.toPlainText())
            dialog.body.setChecked(True)
            self.assertIn("--allow-read", dialog.output.toPlainText())
            self.assertEqual(dialog.access.currentData(), "off")
            self.assertFalse("skill_access" in ui.prefs(home))
