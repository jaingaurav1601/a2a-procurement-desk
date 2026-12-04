"""Visible multi-agent run: each specialist states a position on the proposed award, disagreements are listed,
and the conductor applies the gate rules to resolve them. Positions are built from each specialist's own findings."""
from . import gate
from .common import Timer, envelope


def run(package_id, parts, submittal_text="", candidate=None):
    with Timer() as t:
        bl = parts["bid_leveling"]
        cand = candidate or bl["result"]["recommendation"].get("award")
        sv = gate.vendor_of_submittal(submittal_text, bl["result"]["bids"])
        say = []
        def post(agent, stance, claim, conf=None, ev=None):
            say.append({"agent": agent, "stance": stance, "claim": claim, "confidence": conf, "evidence": ev or []})
        rec = bl["result"]["recommendation"]
        if cand:
            post("bid_leveling", "PROPOSE", f"Award {cand}. " + (rec["reasons"][0] if rec.get("award") == cand else ""), 0.8, [bl["findings"][0]["sources"][0]] if bl["findings"] else [])
        hits = gate.evaluate(cand, "award", parts, sv) if cand else []
        by = lambda r: [h for h in hits if h["rule"] == r]
        sc = parts.get("spec_compliance")
        if sc:
            if by("G1"):
                post("spec_compliance", "OBJECT", f"{cand}'s own submittal fails the spec: {by('G1')[0]['why']}.", 0.9, by("G1")[0]["sources"])
            else:
                post("spec_compliance", "SUPPORT", f"No hard spec deviations found for {cand}'s submittal.", 0.8)
        pq = parts.get("vendor_prequal")
        if pq:
            if by("G2"):
                post("vendor_prequal", "OBJECT", f"{cand} {by('G2')[0]['why']}.", 0.9, by("G2")[0]["sources"])
            elif by("G3"):
                post("vendor_prequal", "CONDITION", f"{cand} passes what it states, but {by('G3')[0]['why']}.", 0.7, by("G3")[0]["sources"])
            else:
                post("vendor_prequal", "SUPPORT", f"{cand} meets all pre-qualification criteria.", 0.85)
        pd = parts.get("product_discovery")
        if pd:
            best = next((p for p in pd["result"]["products"] if p["status"] == "match"), None)
            if best and best["vendor"] == cand:
                post("product_discovery", "SUPPORT", f"{best['product']} from {cand} meets all {pd['result']['requirements']} required parameters in the catalog.", 0.8)
            elif best:
                post("product_discovery", "CONDITION", f"The matching catalog product is {best['product']} from {best['vendor']}, not {cand}.", 0.7)
            else:
                post("product_discovery", "CONDITION", "No catalog product meets every required parameter.", 0.7)
        lt = parts.get("lead_time_forecast")
        dr = parts.get("delivery_risk")
        if lt and dr:
            mine = [p for p in dr["result"]["pos"] if p["vendor"] == cand]
            for p in mine:
                fc = next((f for f in lt["result"]["forecasts"] if f["item"] == p["item"]), None)
                if fc:
                    post("lead_time_forecast", "CONDITION" if fc["p90_weeks"] > fc["quoted_weeks"] * 1.1 else "SUPPORT",
                         f"{p['item']}: quoted {fc['quoted_weeks']:.0f} weeks, history suggests {fc['p10_weeks']:.0f} to {fc['p90_weeks']:.0f} weeks (median {fc['p50_weeks']:.0f}).", 0.8)
        if dr and cand:
            if by("G6"):
                post("delivery_risk", "OBJECT", f"Schedule impact: {by('G6')[0]['why']}. " + "; ".join(next((p["suggested_actions"][:1] for p in dr["result"]["pos"] if p["vendor"] == cand and p["suggested_actions"]), [])), 0.85, by("G6")[0]["sources"])
            else:
                post("delivery_risk", "SUPPORT", f"No late POs for {cand} on the current schedule.", 0.8)
        if by("G4"):
            post("bid_leveling", "CONDITION", f"{cand}: {by('G4')[0]['why']}.", 0.9, by("G4")[0]["sources"])
        if by("G5"):
            post("bid_leveling", "CONDITION", f"Negotiate before award: {by('G5')[0]['why']}.", 0.8, by("G5")[0]["sources"])
        decision = gate.decide(hits)
        objections = [s for s in say if s["stance"] == "OBJECT"]
        conflicts = [f"{o['agent']} objects to the award that bid_leveling proposes" for o in objections]
        if decision == "HOLD":
            verdict = f"HOLD the award to {cand}. The agents block it and chase a revised submittal and the failed criteria, then re-run the gate."
        elif decision == "REVIEW":
            verdict = f"REVIEW: {cand} is the best candidate. The agents hold the award, chase the open items and re-run the gate when they arrive."
        else:
            verdict = f"PASS: no rule objects to awarding {cand}. The agents proceed (simulated)."
        res = {"candidate": cand, "positions": say, "conflicts": conflicts, "resolution": {"rule": "gate G1-G7", "decision": decision, "verdict": verdict,
               "rules_hit": [h["rule"] for h in hits]}, "note": "Positions come from each specialist's own findings. The conductor resolves with fixed, listed rules, not a model."}
    return envelope("debate", package_id, [], res, t.elapsed)
