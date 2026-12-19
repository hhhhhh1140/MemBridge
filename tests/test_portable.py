import json
from contextlib import closing
from pathlib import Path
import tempfile
import unittest

from membridge.catalog import Catalog


class PortableTests(unittest.TestCase):
    def test_manifest(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t).resolve()
            src = root / "import"
            src.mkdir()
            config = {"project": str(root), "sources": {"portable": str(src)}}

            def save():
                (root / "config.json").write_text(json.dumps(config))

            save()
            (src / "a.jsonl").write_text(
                '{"role":"assistant","content":"hi"}\n'
                '{"role":"system","content":"skip"}\n'
                '{"role":"user","content":"skip","hidden":true}\n'
            )
            index = src / "index.jsonl"

            def add(sid, link, **more):
                with index.open("a") as f:
                    print(
                        json.dumps(dict(id=sid, title="共享标题", path=link, project=str(root), **more)),
                        file=f,
                    )

            add("one", "a.jsonl")
            (root / "another.jsonl").write_text("{}")
            add("two", "../another.jsonl")
            add("three", "index.jsonl")
            add("four", str(root / "another.jsonl"))
            add("five", "link.jsonl")
            (src / "link.jsonl").symlink_to(root / "another.jsonl")
            with closing(Catalog(root)) as cat:
                (hit,) = cat.search()["results"]
                (msg,) = cat.read(hit["id"])["messages"]
                self.assertEqual(msg["text"], "hi")
            config["tags"] = {hit["id"]: ["配乐", "配音"]}
            save()
            with closing(Catalog(root)) as cat:
                self.assertEqual(cat.search("配乐")["results"][0]["title"], "共享标题")
                add("one", "a.jsonl", deleted=True)
                self.assertEqual(cat.search()["results"], [])
