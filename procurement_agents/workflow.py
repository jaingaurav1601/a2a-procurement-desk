"""End-to-end workflow: intake -> bid leveling -> spec check -> prequal -> product match -> lead-time forecast -> delivery risk
-> debate -> gate -> vendor chase -> audit. The verdict is automatic; the action it selects is only recorded as simulated in the demo; a human advisor seat is optional and non-blocking. One call, any documents in the documented text formats."""
import json

from . import audit as audit_mod, conductor, debate, gate, vendor_chase
from .common import Timer


def run(docs, action="award", amount_usd=None, candidate=None):
    log = audit_mod.Audit()
    with Timer() as t:
        bids = docs["bids"]
        log.log("intake", f"Received {len(bids)} bid(s), spec '{docs['spec'][0]}', submittal '{docs['submittal'][0]}', "
                          f"{len(docs.get('vendors') or {})} vendor profile(s), catalog {'yes' if docs.get('catalog') and docs['catalog'][1] else 'no'}.",
                {"bids": sorted(bids), "spec": docs["spec"][0], "submittal": docs["submittal"][0]})
        out = conductor.run_docs(docs)
        parts = {p["specialist"]: p for p in out["result"]["specialists"]}
        for name, p in parts.items():
            log.log(name, f"{len(p['findings'])} finding(s), {sum(1 for f in p['findings'] if f['needs_human'])} for a person. model: {p['model']}", p["result"])
        db = debate.run(docs.get("package_id", "PKG"), parts, docs["submittal"][1], candidate)
        log.log("debate", db["result"]["resolution"]["verdict"], db["result"]["positions"])
        cand = db["result"]["candidate"]
        sv = gate.vendor_of_submittal(docs["submittal"][1], parts["bid_leveling"]["result"]["bids"])
        gt = gate.check(docs.get("package_id", "PKG"), cand, action, parts, sv, amount_usd) if cand else None
        if gt:
            log.log("gate", f"{gt['result']['decision']} for {action} of {cand}; rules hit: {', '.join(gt['result']['rules_hit']) or 'none'}", gt["result"])
        ch = vendor_chase.chase(docs.get("package_id", "PKG"), parts, docs["submittal"][1])
        log.log("vendor_chase", f"{ch['result']['count']} follow-up(s) queued and SIMULATED-sent by the chaser, 0 really sent", ch["result"])
        log.log("autonomy", f"Agents acted without waiting for a person. All actions are SIMULATED: no money moved, no email or call was sent. "
                          f"{out['result']['handoff_count']} low-confidence finding(s) were handled by the conservative default and are open to advisor comment.")
        log.log("advisor_seat", "Optional and non-blocking. An advisor may comment or override any decision after the fact; each override is logged here.")
    return {"package_id": docs.get("package_id", "PKG"), "conductor": out, "debate": db, "gate": gt, "chase": ch,
            "audit": log.entries, "audit_valid": audit_mod.verify(log.entries), "total_cost_usd": 0.0,
            "model": "rules-v0.1 (deterministic, no LLM)", "latency_s": round(t.elapsed, 4)}


def advise(result, advisor, comment, override=None):
    """Advisor seat: log a comment or an override after the fact. It never blocks the agents. Returns the new audit entry."""
    log = audit_mod.Audit()
    log.entries = result["audit"]
    e = log.log("advisor_override" if override else "advisor_comment", f"{advisor}: {comment}" + (f" Override: {override}" if override else ""),
                {"advisor": advisor, "override": override})
    result["audit_valid"] = audit_mod.verify(log.entries)
    return e


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Run the full procurement workflow on a data folder")
    ap.add_argument("data_dir", nargs="?", default="data")
    ap.add_argument("--action", choices=["award", "payment"], default="award")
    ap.add_argument("--json", action="store_true")
    ns = ap.parse_args(argv)
    res = run(conductor.load_docs(ns.data_dir), ns.action)
    if ns.json:
        print(json.dumps(res, indent=2))
        return
    print("\n".join(res["conductor"]["result"]["headline"]))
    print("\n== DEBATE")
    for p in res["debate"]["result"]["positions"]:
        print(f"[{p['agent']}] {p['stance']}: {p['claim']}")
    print("\n" + res["debate"]["result"]["resolution"]["verdict"])
    if res["gate"]:
        g = res["gate"]["result"]
        print(f"\n== GATE ({g['action']} {g['vendor']}): {g['decision']}  rules: {', '.join(g['rules_hit']) or 'none'}")
    if res["gate"]:
        print("Action:", res["gate"]["result"]["autonomous_action"])
    print(f"\n== VENDOR CHASE: {res['chase']['result']['count']} follow-up(s) queued, simulated sends only")
    for d in res["chase"]["result"]["drafts"]:
        print(f"- {d['vendor']}: {d['subject']}")
    print(f"\n== AUDIT: {len(res['audit'])} entries, chain valid: {res['audit_valid']}")


if __name__ == "__main__":
    main()
