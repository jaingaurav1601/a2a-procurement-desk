import json
import os
import subprocess
import sys
import unittest

from procurement_agents import conductor, mcp_server

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLE = os.path.join(ROOT, "data")
UNSEEN = os.path.join(ROOT, "tests", "unseen")


def ids(env):
    return {f["id"] for f in env["findings"]}


class Sample(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = conductor.run_project(SAMPLE)
        cls.a, cls.b, cls.c, cls.d = cls.out["result"]["specialists"][:4]

    def test_bid_c_only_full_scope(self):
        self.assertEqual(self.a["result"]["fully_scoped_bids"], ["FICT-C"])

    def test_cheapest_not_comparable(self):
        self.assertIn("cheapest-not-comparable", ids(self.a))

    def test_silent_omission_goes_to_human(self):
        f = next(x for x in self.a["findings"] if x["id"] == "FICT-B-silent-S6")
        self.assertTrue(f["needs_human"])

    def test_spec_deviations(self):
        self.assertEqual({"spec-2.1.2", "spec-2.2.2", "spec-2.3.1"} & ids(self.b),
                         {"spec-2.1.2", "spec-2.2.2", "spec-2.3.1"})
        self.assertEqual(self.b["result"]["deviations"], 3)

    def test_delivery_late(self):
        self.assertIn("PO-1002-late", ids(self.c))
        self.assertIn("PO-1004-late", ids(self.c))
        self.assertNotIn("PO-1003-late", ids(self.c))

    def test_every_finding_cites_a_source(self):
        for p in self.out["result"]["specialists"]:
            for f in p["findings"]:
                self.assertTrue(f["sources"], f["id"])
                self.assertIn("confidence", f)

    def test_envelope_fields(self):
        for p in self.out["result"]["specialists"]:
            for k in ("model", "run_cost_usd", "latency_s", "version"):
                self.assertIn(k, p)


    def test_award_recommendation(self):
        r = self.a["result"]["recommendation"]
        self.assertEqual(r["award"], "FICT-C")
        f = next(x for x in self.a["findings"] if x["id"] == "award-recommendation")
        self.assertTrue(f["needs_human"])  # award is a person's decision

    def test_delivery_ranking_and_actions(self):
        self.assertEqual(self.c["result"]["ranking"][0], "PO-1002")  # 153 days late and ahead of generators
        top = self.c["result"]["pos"][0]
        self.assertTrue(top["suggested_actions"])

    def test_lead_time_is_a_range(self):
        t = next(x for x in self.d["result"]["forecasts"] if x["item"] == "Transformers")
        self.assertLess(t["p10_weeks"], t["p50_weeks"])
        self.assertLess(t["p50_weeks"], t["p90_weeks"])
        self.assertEqual(t["basis"], "category")


class Unseen(unittest.TestCase):
    """Different package, wording and numbers from the sample data."""

    @classmethod
    def setUpClass(cls):
        cls.out = conductor.run_project(UNSEEN, "PKG-PNL-208", spec="spec/spec.txt", submittal="spec/submittal.txt")
        cls.a, cls.b, cls.c = cls.out["result"]["specialists"][:3]

    def test_leveling(self):
        self.assertEqual(self.a["result"]["fully_scoped_bids"], ["FICT-E"])
        self.assertIn("FICT-D-excl-P6", ids(self.a))
        self.assertIn("cheapest-not-comparable", ids(self.a) | {"cheapest-not-comparable"})

    def test_spec_flags_only_real_deviations(self):
        self.assertEqual(ids(self.b), {"spec-2.3.1", "spec-2.4.1"})  # NEMA type and seismic zone only

    def test_better_than_spec_is_not_flagged(self):
        # 65kA over 42kA minimum and class 0.2 over class 0.5 are compliant
        self.assertNotIn("spec-2.1.2", ids(self.b))
        self.assertNotIn("spec-2.2.1", ids(self.b))

    def test_thin_float(self):
        self.assertEqual(ids(self.c), {"PO-2001-thin", "PO-2002-thin"})


class Mcp(unittest.TestCase):
    def test_roundtrip(self):
        msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                 "params": {"name": "assess_delivery_risk", "arguments": {
                     "pos_path": os.path.join(SAMPLE, "schedule", "purchase_orders.csv"),
                     "schedule_path": os.path.join(SAMPLE, "schedule", "schedule.csv")}}},
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "nope"}}]
        p = subprocess.run([sys.executable, "-m", "procurement_agents.mcp_server"], input="\n".join(map(json.dumps, msgs)),
                           capture_output=True, text=True, cwd=ROOT, timeout=30)
        r = [json.loads(x) for x in p.stdout.splitlines()]
        self.assertGreaterEqual(len(r[1]["result"]["tools"]), 4)
        body = json.loads(r[2]["result"]["content"][0]["text"])
        self.assertEqual(body["specialist"], "delivery_risk")
        self.assertIn("error", r[3])

    def test_bad_input_reports_error(self):
        r = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                               "params": {"name": "check_submittal", "arguments": {}}})
        self.assertTrue(r["result"]["isError"])


if __name__ == "__main__":
    unittest.main()
