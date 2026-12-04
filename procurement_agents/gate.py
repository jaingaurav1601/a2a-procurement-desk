"""Check before money moves: a generic control that returns PASS, HOLD or REVIEW before an award or a payment.
PASS   = no rule objected: the agents proceed (in the demo, a simulated release).
HOLD   = a hard rule failed: the agents block the award or payment and chase the fix.
REVIEW = a fact is missing or a condition is open: the agents hold the money (conservative default), chase the missing fact,
         and re-run the gate when it arrives. Nobody has to answer for the system to act.
A human advisor may comment or override afterwards; the override is logged. Every rule hit cites the findings and documents behind it.
In this demo no real money moves and nothing is really sent."""
from .common import Timer, envelope, finding, src

RULES = {
    "G1": ("HOLD", "Vendor's own submittal deviates from the spec"),
    "G2": ("HOLD", "Vendor fails a pre-qualification criterion"),
    "G3": ("REVIEW", "A pre-qualification fact is not stated"),
    "G4": ("REVIEW", "Bid does not cover the full RFQ scope"),
    "G5": ("REVIEW", "Bid carries payment or delivery conditions that need negotiation"),
    "G6": ("REVIEW", "A purchase order for this vendor is forecast to miss its need date"),
    "G7": ("REVIEW", "Findings for this vendor still need a person"),
    "G0": ("REVIEW", "No specialist evidence for this vendor: nothing was checked, so the money stays held"),
    "G8": ("REVIEW", "The submittal could not be matched to a vendor: its spec deviations stay an open item"),
}


def vendor_of_submittal(submittal_text, bids):
    """Match the submittal to a bidder by name in its first five lines. No match or more than one match returns None (open item, rule G8)."""
    head = " ".join((submittal_text or "").splitlines()[:5]).lower()
    found = []
    for r in bids:
        name = r["vendor"].split("(")[0].strip().lower()
        if name and name in head and r["bid"] not in found:
            found.append(r["bid"])
    return found[0] if len(found) == 1 else None


def evaluate(vendor, action, parts, submittal_vendor=None, amount_usd=None, payment_kind=None):
    """parts: {specialist_name: envelope}. Returns the hits that apply to `vendor` for `action` ('award' or 'payment')."""
    hits = []
    add = lambda rid, why, sources, conf=0.85: hits.append({"rule": rid, "level": RULES[rid][0], "title": RULES[rid][1], "why": why,
                                                             "sources": sources, "confidence": conf})
    bl = parts.get("bid_leveling")
    row = next((r for r in bl["result"]["bids"] if r["bid"] == vendor), None) if bl else None
    sc = parts.get("spec_compliance")
    pq0 = parts.get("vendor_prequal")
    known = bool(row) or bool(pq0 and any(r["vendor"] == vendor for r in pq0["result"]["vendors"]))
    if not known:
        add("G0", f"No bid or pre-qualification record for '{vendor}' in the supplied documents; the gate never passes on no evidence.", [src("gate", "no evidence")], 0.95)
    if sc and not submittal_vendor:
        add("G8", "A submittal was supplied but its first line does not name any bidder, so it is not tied to any vendor. Treat its deviations as open for every vendor until matched.", [src("submittal", "first line")], 0.8)
    if sc and submittal_vendor == vendor and sc["result"]["deviations"]:
        devs = [c for c in sc["result"]["clauses"] if c["status"] == "deviation"]
        ids = {"spec-" + c["clause"] for c in devs}
        srcs = [s for f in sc["findings"] if f["id"] in ids for s in f["sources"]][:3] or [src("submittal", "whole")]
        add("G1", f"{len(devs)} hard deviation(s) from the spec: " + ", ".join(f"clause {c['clause']} ({c['topic']})" for c in devs[:4]), srcs, 0.9)
    pq = parts.get("vendor_prequal")
    prow = next((r for r in pq["result"]["vendors"] if r["vendor"] == vendor), None) if pq else None
    if prow and prow["failed"]:
        srcs = [s for f in pq["findings"] if f["id"].startswith(f"prequal-{vendor}-fail") for s in f["sources"]][:3]
        add("G2", "fails: " + "; ".join(prow["failed"]), srcs, 0.9)
    if prow and prow["unverified"]:
        srcs = [s for f in pq["findings"] if f["id"].startswith(f"prequal-{vendor}-unverified") for s in f["sources"]][:2]
        add("G3", "not stated: " + "; ".join(prow["unverified"]), srcs, 0.7)
    if row and row["missing_scope"]:
        add("G4", f"covers {row['scope_covered']} of {row['scope_total']} items; missing " + ", ".join(row["missing_scope"]), [src(f"{vendor}.txt", "Scope list")], 0.9)
    if row:
        conds = [t for t in row["terms"] if t["impact"] in ("payment", "schedule", "delivery") or "advance" in t["text"].lower() or "contingent" in t["text"].lower()]
        if conds:
            add("G5", "; ".join(t["text"] for t in conds[:3]), [src(f"{vendor}.txt", "Commercial conditions", conds[0]["text"])], 0.8)
    dr = parts.get("delivery_risk")
    if dr:
        late = [p for p in dr["result"]["pos"] if p["vendor"] == vendor and (p["status"] in ("late", "at_risk") or p["float_days"] < 0)]
        if late:
            add("G6", "; ".join(f"{p['po']} {p['item']}: float {p['float_days']} d" + (f", P90 {p['p90_float_days']} d" if p.get("p90_float_days") is not None else "") for p in late),
                [src("purchase_orders.csv", p["po"]) for p in late][:3], 0.85)
    human = [f for p in parts.values() for f in p["findings"] if f["needs_human"] and f["id"] != "award-recommendation" and vendor in (f["statement"] + " ".join(s["document"] for s in f["sources"]))]
    if human and not hits:
        add("G7", f"{len(human)} finding(s) for {vendor} are flagged for a person", human[0]["sources"][:2], 0.6)
    return hits


def decide(hits):
    levels = {h["level"] for h in hits}
    return "HOLD" if "HOLD" in levels else ("REVIEW" if "REVIEW" in levels else "PASS")


def check(package_id, vendor, action, parts, submittal_vendor=None, amount_usd=None):
    """Return an envelope whose result.decision is PASS, HOLD or REVIEW."""
    with Timer() as t:
        if action not in ("award", "payment"):
            raise ValueError("action must be 'award' or 'payment'")
        hits = evaluate(vendor, action, parts, submittal_vendor, amount_usd)
        decision = decide(hits)
        what = f"{action} of {'$' + format(int(amount_usd), ',') + ' to ' if amount_usd else ''}{vendor}"
        fs = []
        for h in hits:
            fs.append(finding(f"gate-{h['rule']}-{vendor}", f"{h['rule']} {h['level']}: {h['title']}. {h['why']}.", h["sources"] or [src("gate", h["rule"])],
                              h["confidence"]))
        if decision == "PASS":
            fs.append(finding(f"gate-pass-{vendor}", f"No rule objected to the {what}. The agents proceed (simulated).", [src("gate", "all rules")], 0.8))
    res = {"vendor": vendor, "action": action, "amount_usd": amount_usd, "decision": decision, "rules_hit": [h["rule"] for h in hits],
           "hits": hits, "rules_checked": RULES_LIST(),
           "autonomous_action": ACTIONS[decision].format(action=action, vendor=vendor),
           "note": "The verdict is automatic (rules, no human needed). The action it selects is only recorded as simulated: no money moves."}
    return envelope("gate", package_id, fs, res, t.elapsed)


ACTIONS = {"PASS": "Release the {action} to {vendor} (SIMULATED)",
           "HOLD": "Block the {action} to {vendor} and chase the fixes (SIMULATED)",
           "REVIEW": "Hold the {action} to {vendor}, chase the missing facts, re-run the gate when they arrive (SIMULATED)"}


def RULES_LIST():
    return [{"rule": k, "level": v[0], "title": v[1]} for k, v in RULES.items()]
