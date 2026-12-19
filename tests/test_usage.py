"""Synthetic fixtures only. Never open a developer's real usage logs."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from codex_usage import parse_rollout

ROOT = Path(__file__).resolve().parents[1]
NATIVE = "00000000-0000-4000-8000-000000000001"
USAGE = dict(input_tokens=100, cached_input_tokens=70, output_tokens=20,
             reasoning_output_tokens=6, total_tokens=120)


def event(kind, **payload):
    return json.dumps(dict(timestamp="2026-01-01T00:00:00Z", type=kind, payload=payload))


class LocalUsageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.env = dict(os.environ, PYTHONUTF8="1")
        for key in ("CODEX_HOME", "T3_USERDATA_DIR", "T3_AGY_CACHE_DIR", "COCKPIT_TOOLS_DIR"):
            self.env[key] = str(self.root / key)
        self.log = self.root / "CODEX_HOME" / "sessions" / f"rollout-2026-01-01T00-00-00-{NATIVE}.jsonl"
        self.log.parent.mkdir(parents=True)
        self.record = event("token_usage_record", thread_id=NATIVE, response_id="one", usage=USAGE)
        self.legacy = event("event_msg", type="token_count",
                            info=dict(total_token_usage=USAGE, last_token_usage=USAGE))

    def write(self, *rows):
        self.log.write_text("\n".join(rows) + "\n", encoding="utf8")

    def run_script(self, *args, stdin=""):
        result = subprocess.run([sys.executable, *args], cwd=ROOT, env=self.env,
                                input=stdin, capture_output=True, encoding="utf8", check=True)
        return json.loads(result.stdout)

    def test_precedence_and_deduplication(self):
        self.write(event("turn_context", model="example-model"), self.record, self.record,
                   self.legacy, event("token_usage_record", thread_id="other", usage=USAGE), "{")
        rows = parse_rollout(self.log, NATIVE)
        self.assertEqual(list(rows), ["one"])
        self.assertEqual(rows["one"][1:], ("example-model", 30, 20, 6, 14, 70))

    def test_legacy_duplicate(self):
        self.write(self.legacy, self.legacy)
        self.assertEqual(len(parse_rollout(self.log, NATIVE)), 1)

    def test_incremental_refresh(self):
        self.write(self.record)
        for expected in (1, 0):
            data = self.run_script("agy_local_usage.py", "--json")
            self.assertEqual(data["meta"]["updated_convs"], expected)
            session, = data["ranges"]["0"]["sessions"]
            self.assertEqual(session["total_tokens"], 120)
            self.assertEqual(session["instance_id"], "codex_unlinked")
            self.assertIsNone(session["cost_usd"])
        self.write(self.record, event("token_usage_record", response_id="two", usage=USAGE))
        data = self.run_script("agy_local_usage.py", "--json")
        self.assertEqual(data["ranges"]["0"]["sessions"][0]["total_tokens"], 240)

    def test_empty_and_mcp(self):
        data = self.run_script("agy_local_usage.py", "--json")
        self.assertEqual(data["meta"]["total_requests"], 0)
        result = self.run_script("mcp_server.py", stdin='{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n')
        self.assertIn("show_agy_usage_dashboard", [tool["name"] for tool in result["result"]["tools"]])
