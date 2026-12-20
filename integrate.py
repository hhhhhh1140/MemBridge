"""Build private, self-contained local plugins using the selected interpreter."""
import argparse
import json
import os
import sys
from pathlib import Path

from bundle_skill import APP, contents
from membridge import __version__


def write(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


def build(target, home):
    market = home / ".membridge" / "marketplace"
    if target == "codex":
        dest = market / "plugins/membridge"
    elif target == "antigravity":
        dest = home / ".gemini/config/plugins/membridge"
    else:
        raise ValueError("未知客户端")
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    for rel, data in contents():
        if rel.startswith("scripts/runtime/"):
            path = dest / rel[len("scripts/runtime/") :]
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(data)
    for name in ("harness.py", "membridge/panel.py", "membridge/panel.html", "membridge/server.py"):
        (dest / name).write_bytes((APP / name).read_bytes())
    icon = "./membridge/icon.svg"
    (dest / icon).write_bytes((APP / icon).read_bytes())
    meta = dict(name="membridge", version=__version__, description="按项目整理本机跨 AI 会话，在对话旁搜索和接续。")
    config = {
        "mcpServers": {
            "projects": {"command": sys.executable, "args": ["-B", str(dest / "harness.py")]}
        }
    }
    if target == "codex":
        write(
            dest / ".codex-plugin/plugin.json",
            dict(
                meta,
                mcpServers="./.mcp.json",
                interface={
                    "displayName": "MemBridge",
                    "shortDescription": meta["description"],
                    "category": "Productivity",
                    "brandColor": "#087565",
                    "composerIcon": icon,
                    "logo": icon,
                },
            ),
        )
        write(dest / ".mcp.json", config)
        write(
            market / ".agents/plugins/marketplace.json",
            {
                "name": "membridge-local",
                "interface": {"displayName": "MemBridge Local"},
                "plugins": [
                    {
                        "name": "membridge",
                        "category": "Productivity",
                        "source": {"source": "local", "path": "./plugins/membridge"},
                        "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
                    }
                ],
            },
        )
    else:
        write(dest / "plugin.json", dict(meta, displayName="MemBridge", author={"name": "MemBridge"}))
        write(dest / "mcp_config.json", config)
    return dest


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("targets", nargs="+", choices=("codex", "antigravity"))
    for target in parser.parse_args().targets:
        print(build(target, Path.home()))
