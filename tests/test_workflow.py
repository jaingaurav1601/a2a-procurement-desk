import json
import os
import unittest

from procurement_agents import audit, conductor, criteria, gate, product_discovery, vendor_prequal, webapi, workflow

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")


class Criteria(unittest.TestCase):
    def test_judge(self):
        self.assertEqual(criteria.judge(">=", "3,000,000", "5,000,000"), "pass")
        self.assertEqual(criteria.judge(">=", "3000000", "2,000,000"), "fail")
        self.assertEqual(criteria.judge("<=", "1.0", "not stated"), "unknown")
        self.assertEqual(criteria.judge("yes", "", "not stated"), "unknown")
        self.assertEqual(criteria.judge("=", "copper", "aluminum"), "fail")

    def test_missing_is_never_pass(self):
        self.assertEqual(criteria.judge(">=", "5", None), "unknown")


class Prequal(unittest.TestCase):
    def test_sample(self):
        d = conductor.load_docs(DATA)
        o = vendor_prequal.prequal("P", "req", d["prequal_req"][1], d["vendors"])
        st = {r["vendor"]: r["status"] for r in o["result"]["vendors"]}
        self.assertEqual(st, {"FICT-A": "fails", "FICT-B": "fails", "FICT-C": "incomplete"})
        self.assertTrue(all(f["sources"] for f in o["findings"]))

    def test_unseen_vendor_and_unreadable(self):
        req = 'criterion,op,value\nYears in business,>=,10\n'
        o = vendor_prequal.prequal("P", "req", req, {"x.txt": "VENDOR V1: Zed (fictional)\nYears in business: 12\n", "y.txt": "garbage"})
        self.assertEqual(o["result"]["vendors"][0]["status"], "qualified")
        self.assertTrue(any("unreadable" in f["id"] for f in o["findings"]))


class Products(unittest.TestCase):
    def test_only_catalog_products(self):
        d = conductor.load_docs(DATA)
        o = product_discovery.discover("P", "n", d["catalog_req"][1], "c", d["catalog"][1])
        self.assertEqual(o["result"]["best"], "CS-3200")
        self.assertEqual({p["product"] for p in o["result"]["products"]}, {"CS-3200", "AL-3200", "BP-2500"})
        bp = next(p for p in o["result"]["products"] if p["product"] == "BP-2500")
        self.assertIn("Metering accuracy class", bp["unknown"])


class Gate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.res = workflow.run(conductor.load_docs(DATA))
        cls.parts = {p["specialist"]: p for p in cls.res["conductor"]["result"]["specialists"]}

    def test_award_hold_for_c(self):
        g = self.res["gate"]["result"]
        self.assertEqual(g["decision"], "HOLD")
        self.assertIn("G1", g["rules_hit"])
        self.assertIn("SIMULATED", g["autonomous_action"])

    def test_hits_cite_sources(self):
        for h in self.res["gate"]["result"]["hits"]:
            self.assertTrue(h["sources"], h["rule"])

    def test_pass_when_clean(self):
        # a vendor with no hits passes: fabricate a clean parts view
        parts = {"bid_leveling": {"result": {"bids": [{"bid": "V", "vendor": "V", "missing_scope": [], "terms": [], "scope_covered": 3, "scope_total": 3}]}, "findings": []}}
        self.assertEqual(gate.decide(gate.evaluate("V", "award", parts)), "PASS")

    def test_payment_gate(self):
        r = gate.check("P", "FICT-B", "payment", self.parts, None, 50000)
        self.assertEqual(r["result"]["decision"], "HOLD")
        with self.assertRaises(ValueError):
            gate.check("P", "FICT-B", "refund", self.parts)

    def test_review_level(self):
        h = [{"level": "REVIEW"}]
        self.assertEqual(gate.decide(h), "REVIEW")
        self.assertEqual(gate.decide(h + [{"level": "HOLD"}]), "HOLD")


class Workflow(unittest.TestCase):
    def test_debate_has_objection_and_resolution(self):
        r = workflow.run(conductor.load_docs(DATA))
        stances = {p["stance"] for p in r["debate"]["result"]["positions"]}
        self.assertTrue({"PROPOSE", "OBJECT", "SUPPORT", "CONDITION"} <= stances)
        self.assertEqual(r["debate"]["result"]["resolution"]["decision"], "HOLD")

    def test_chase_is_simulated_only(self):
        r = workflow.run(conductor.load_docs(DATA))
        c = r["chase"]["result"]
        self.assertEqual(c["sent"], 0)
        self.assertGreater(c["simulated_sent"], 0)
        for d in c["drafts"]:
            self.assertIn("not on file", d["to"])
            self.assertIn("SIMULATED", d["status"])
            self.assertNotIn("@", d["to"])

    def test_audit_chain(self):
        r = workflow.run(conductor.load_docs(DATA))
        self.assertTrue(r["audit_valid"])
        e = r["audit"]
        e[3]["summary"] = "tampered"
        self.assertFalse(audit.verify(e))

    def test_advisor_override_is_logged_and_nonblocking(self):
        r = workflow.run(conductor.load_docs(DATA))
        n = len(r["audit"])
        workflow.advise(r, "advisor", "I disagree", override="PASS")
        self.assertEqual(len(r["audit"]), n + 1)
        self.assertEqual(r["audit"][-1]["stage"], "advisor_override")
        self.assertTrue(r["audit_valid"])
        self.assertEqual(r["gate"]["result"]["decision"], "HOLD")  # the original verdict stays on record

    def test_webapi_inline_and_errors(self):
        d = conductor.load_docs(DATA)
        inp = {"scope": d["scope"][1], "bids": d["bids"], "spec": d["spec"][1], "submittal": d["submittal"][1], "pos": d["pos"][1], "schedule": d["schedule"][1]}
        o = json.loads(webapi.run_json(json.dumps(inp)))
        self.assertIn("gate", o)
        self.assertIn("missing input", json.loads(webapi.run_json("{}"))["error"])
        self.assertIn("error", json.loads(webapi.run_json("not json")))


if __name__ == "__main__":
    unittest.main()


class FixAndPass(unittest.TestCase):
    def test_hold_to_review_to_pass(self):
        d = conductor.load_docs(DATA)
        self.assertEqual(workflow.run(d)["gate"]["result"]["decision"], "HOLD")
        s = d["submittal"][1].replace("aluminum", "copper").replace("main only", "main and all feeders").replace("class 1.0", "class 0.5") \
            .replace("front and rear access", "front access").replace("1 attendee", "2 attendees")
        d["submittal"] = (d["submittal"][0], s)
        self.assertEqual(workflow.run(d)["gate"]["result"]["decision"], "REVIEW")
        d["vendors"]["FICT-C.txt"] += "Audited financial statements provided: yes\n"
        d["bids"]["FICT-C.txt"] = d["bids"]["FICT-C.txt"].replace("  - 50% advance payment required\n", "  - Price valid 60 days\n") \
            .replace("  - Delivery date contingent on receipt of approved drawings within 10 days of order\n", "")
        self.assertEqual(workflow.run(d)["gate"]["result"]["decision"], "PASS")
