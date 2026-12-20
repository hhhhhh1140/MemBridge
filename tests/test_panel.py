import base64
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from integrate import build
from membridge import panel, server
from membridge.library import profiles, update, use_skill
from membridge.samples import populate


class PanelTests(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.home = Path(sandbox.name).resolve()
        self.base = self.home / ".membridge"
        populate(self.base)

    def request(self, method, **params):
        return server.respond(
            self.base, False, dict(jsonrpc="2.0", id=1, method=method, params=params), panel=panel
        )

    def test_both_hosts(self):
        init = self.request("initialize")["result"]
        self.assertIn("resources", init["capabilities"])
        entry, helper = self.request("tools/list")["result"]["tools"]
        self.assertEqual(helper["_meta"]["ui"]["visibility"], ["app"])
        for host, target in [("openai/ui", "thread"), ("com.google.antigravity/ui", "aux_pane")]:
            self.assertEqual(
                {x["type"] for x in entry["_meta"][host]["entrypoints"]}, {target, "global"}
            )
        uri = entry["_meta"]["ui"]["resourceUri"]
        doc = self.request("resources/read", uri=uri)["result"]["contents"][0]
        self.assertIn("ui/initialize", doc["text"])
        self.assertEqual(doc["mimeType"], "text/html;profile=mcp-app")
        self.assertNotIn("http://", doc["text"])
        self.assertNotIn("https://", doc["text"])
        self.assertIn("result", self.request("tools/call", name=entry["name"], arguments={}))
        self.assertIn("error", self.request("resources/read", uri="file:///etc/hosts"))
        for name, args in [
            ("read_history", {}),
            ("membridge_index", {"home": "/"}),
            ("membridge_projects", {"read": True}),
        ]:
            self.assertIn("error", self.request("tools/call", name=name, arguments=args))

    def test_modern_host_resource_discovery(self):
        meta = {server.PREFIX + "protocolVersion": server.MODERN}
        for method in ("resources/list", "resources/templates/list", "resources/read"):
            args = {"uri": panel.URI} if method == "resources/read" else {}
            result = self.request(method, _meta=meta, **args)["result"]
            self.assertEqual((result["ttlMs"], result["cacheScope"]), (0, "private"))
        result = self.request("tools/call", _meta=meta, name="membridge_projects")["result"]
        self.assertNotIn("ttlMs", result)

    def test_scopes_title_only_and_revocation(self):
        self.assertEqual(panel.projects(self.base)["groups"], [])
        folders = list(profiles(self.base))
        cfg = update(folders[0], skill_access="titles")
        update(folders[1], skill_access="read", inbox=True)
        payload = self.request(
            "tools/call",
            name="membridge_index",
            _meta={server.PREFIX + "protocolVersion": server.MODERN},
        )["result"]
        groups = payload["_meta"]["membridge/index"]["groups"]
        self.assertEqual(len(groups), 1)
        group = groups[0]
        self.assertFalse(group["read"])
        self.assertNotIn(str(self.home), json.dumps(payload))
        item = group["items"][0]
        self.assertEqual(set(item), {"id", "title", "tags", "updated", "source", "star"})
        self.assertNotIn(item["id"], json.dumps(payload["content"]))
        self.assertEqual(
            use_skill(self.base, cfg["project"], query=item["id"])["results"][0]["id"], item["id"]
        )
        with self.assertRaises(ValueError):
            use_skill(self.base, cfg["project"], uid=item["id"])
        update(folders[0], skill_access="off")
        self.assertEqual(panel.projects(self.base)["groups"], [])

    def test_codex_icon_matches_panel_and_resource(self):
        dest = build("codex", self.home)
        manifest = json.loads((dest / ".codex-plugin/plugin.json").read_text())
        interface = manifest["interface"]
        tool = self.request("tools/list")["result"]["tools"][0]
        resource = self.request("resources/list")["result"]["resources"][0]
        self.assertEqual(tool["icons"], resource["icons"])
        prefix, data = tool["icons"][0]["src"].split(",", 1)
        self.assertEqual(prefix, "data:image/svg+xml;base64")
        for key in ("logo", "composerIcon"):
            self.assertEqual((dest / interface[key]).read_bytes(), base64.b64decode(data))

    def test_actual_plugin_commands(self):
        for app, file in [("codex", ".mcp.json"), ("antigravity", "mcp_config.json")]:
            dest = build(app, self.home)
            with self.assertRaises(FileExistsError):
                build(app, self.home)
            server_info = next(iter(json.loads((dest / file).read_text())["mcpServers"].values()))
            req = json.dumps(dict(jsonrpc="2.0", id=0, method="tools/list")) + "\n"
            output = subprocess.check_output(
                [server_info["command"], *server_info["args"]],
                input=req,
                text=True,
                cwd=self.home,
                env={**os.environ, "HOME": str(self.home)},
            )
            self.assertEqual(json.loads(output)["result"]["tools"][0]["name"], "membridge_projects")
            self.assertFalse(list(dest.rglob("*.sqlite")))

    def test_permissions_require_exact_root(self):
        from access import set_access

        home, cfg = next(iter(profiles(self.base).items()))
        root = Path(cfg["project"])
        with self.assertRaises(ValueError):
            set_access(self.base, root / "child", "read")
        set_access(self.base, root, "titles")
        self.assertEqual(profiles(self.base)[home]["skill_access"], "titles")
        set_access(self.base, root, "off")
        self.assertFalse(panel.projects(self.base)["groups"])

    def test_ide_package_uses_native_tree_and_isolated_index(self):
        from bundle_ide import bundle
        from zipfile import ZipFile
        import sys

        file = self.home / "test.vsix"
        bundle(file)
        with ZipFile(file) as archive:
            archive.extractall(self.home / "ide")
        dest = self.home / "ide/extension"
        view = json.loads((dest / "package.json").read_text())["contributes"]["views"]["membridge"][0]
        self.assertEqual(view["id"], "membridge.projects")
        update(next(iter(profiles(self.base))), skill_access="titles")
        data = subprocess.check_output(
            [sys.executable, "-I", "-B", str(dest / "index.py")],
            cwd=dest,
            env={**os.environ, "HOME": str(self.home), "USERPROFILE": str(self.home)},
        )
        self.assertEqual(len(json.loads(data)["groups"]), 1)
