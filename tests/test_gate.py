import unittest


class NoEvidenceTests(unittest.TestCase):
    def test_empty_parts_never_pass(self):
        from procurement_agents import gate
        r = gate.check("PKG", "Unknown Co", "payment", {}, None, 999999)
        self.assertEqual(r["result"]["decision"], "REVIEW")
        self.assertIn("G0", r["result"]["rules_hit"])

    def test_unmatched_submittal_is_open_item(self):
        from procurement_agents import gate
        self.assertIsNone(gate.vendor_of_submittal("Submittal for somebody else\n", [{"vendor": "Acme (x)", "bid": "A"}]))
