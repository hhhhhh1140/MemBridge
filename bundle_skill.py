"""Create a portable offline skill. No local data, profiles or environment files."""
import argparse
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

APP = Path(__file__).resolve().parent


def contents():
    folder = APP / "skills/membridge"
    for rel in ("SKILL.md", "agents/openai.yaml", "scripts/use.py"):
        yield rel, (folder / rel).read_bytes()
    for module in (
        "__init__",
        "common",
        "catalog",
        "primary",
        "domestic",
        "extended",
        "portable",
        "library",
    ):
        file = APP / "membridge" / (module + ".py")
        yield "scripts/runtime/membridge/" + file.name, file.read_bytes()


def install(folder):
    root = Path(folder).expanduser() / "membridge"
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name, data in contents():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return root


def bundle(path):
    with ZipFile(path, "x", compression=ZIP_DEFLATED) as z:
        for name, data in contents():
            z.writestr("membridge/" + name, data)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--install", type=Path)
    group.add_argument("--zip", type=Path)
    a = p.parse_args()
    if a.install:
        print(install(a.install))
    else:
        bundle(a.zip)
