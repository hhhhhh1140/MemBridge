from pathlib import Path
import tempfile
import unittest

from membridge.common import lines, MAX_LINE, edges
from membridge.server import respond


class LimitsTest(unittest.TestCase):
    def test_oversized_and_truncated(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "fake.jsonl"
            file.write_bytes(
                b'{"a":1}\n{"huge":"' + b"x" * (MAX_LINE + 1) + b'"}\n{"b":2}\n{"broken":'
            )
            self.assertEqual(list(lines(file)), [{"a": 1}, {"b": 2}])
            self.assertEqual(list(edges(file)), [{"a": 1}, {"b": 2}])

    def test_unknown_method_and_notifications(self):
        req = {"jsonrpc": "2.0", "method": "tools/list", "id": 1}
        tools = respond(None, False, req)["result"]["tools"]
        self.assertEqual([t["name"] for t in tools], ["search_history"])
        self.assertNotIn("body", tools[0]["inputSchema"]["properties"])
        req["method"] = "write_history"
        self.assertEqual(respond(None, False, req)["error"]["code"], -32601)
        del req["id"]
        self.assertIsNone(respond(None, False, req))
