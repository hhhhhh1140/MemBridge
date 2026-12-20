"""Package the IDE view locally. Rebuild on each machine for its own Python path."""
import argparse
import json
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from bundle_skill import APP, contents
from membridge import __version__

IDE = APP / "integrations/ide"
MANIFEST = f"""<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
  <Metadata>
    <Identity Language="en-US" Id="membridge" Publisher="membridge-local" Version="{__version__}"/>
    <DisplayName>MemBridge</DisplayName><Description>Local AI project history</Description>
    <Categories>Other</Categories>
    <Properties>
      <Property Id="Microsoft.VisualStudio.Code.Engine" Value="^1.85.0"/>
      <Property Id="Microsoft.VisualStudio.Code.ExtensionKind" Value="ui"/>
    </Properties>
  </Metadata>
  <Installation><InstallationTarget Id="Microsoft.VisualStudio.Code"/></Installation>
  <Dependencies/>
  <Assets>
    <Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/>
  </Assets>
</PackageManifest>"""
TYPES = """<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="vsixmanifest" ContentType="text/xml"/>
<Default Extension="json" ContentType="application/json"/>
<Default Extension="svg" ContentType="image/svg+xml"/>
<Default Extension="js" ContentType="application/javascript"/>
<Default Extension="py" ContentType="text/plain"/>
</Types>"""


def bundle(path):
    assert json.loads((IDE / "package.json").read_text())["version"] == __version__
    with ZipFile(path, "x", ZIP_DEFLATED) as out:
        out.writestr("extension.vsixmanifest", MANIFEST)
        out.writestr("[Content_Types].xml", TYPES)
        out.writestr("extension/local.json", json.dumps({"python": sys.executable}))
        for name in ("package.json", "extension.js", "index.py", "folders.svg"):
            out.write(IDE / name, "extension/" + name)
        for rel, data in contents():
            if rel.startswith("scripts/runtime/"):
                out.writestr("extension/" + rel[len("scripts/runtime/") :], data)
        for module in ("panel", "server"):
            file = APP / "membridge" / (module + ".py")
            out.write(file, "extension/membridge/" + file.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("vsix", type=Path)
    bundle(parser.parse_args().vsix)
