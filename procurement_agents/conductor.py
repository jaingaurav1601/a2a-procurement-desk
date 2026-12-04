"""Conductor: runs the three specialists on a project folder and builds one answer with a human hand-off list."""
import json
import os

from . import bid_leveling, delivery_risk, lead_time, spec_compliance
from .common import Timer, envelope, finding, src


def ra_rows(a):
    return a["result"]["bids"]


def _read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def run_project(data_dir, package_id="PKG-SWGR-480", spec="spec/spec_26_24_13.txt",
                submittal="spec/submittal_C_revA.txt", bids_dir="bids", scope="bids/rfq_scope.csv",
                pos="schedule/purchase_orders.csv", schedule="schedule/schedule.csv",
                history="history/lead_time_history.csv"):
    j = lambda *p: os.path.join(data_dir, *p)
    bids = {f[:-4]: _read(j(bids_dir, f)) for f in sorted(os.listdir(j(bids_dir))) if f.endswith(".txt")}
    with Timer() as t:
        a = bid_leveling.level(package_id, _read(j(scope)), bids)
        b = spec_compliance.check(package_id, os.path.basename(spec), _read(j(spec)), os.path.basename(submittal), _read(j(submittal)))
        hist_path = j(history)
        hist_text = _read(hist_path) if os.path.exists(hist_path) else None
        c = delivery_risk.assess(package_id, os.path.basename(pos), _read(j(pos)), os.path.basename(schedule), _read(j(schedule)),
                                 os.path.basename(history), hist_text)
        d = None
        if hist_text:
            import csv, io
            items = [{"item": r["item"], "quoted_weeks": int(__import__("re").search(r"(\d+)", r["lead_note"]).group(1))}
                     for r in csv.DictReader(io.StringIO(_read(j(pos))))]
            d = lead_time.forecast(package_id, os.path.basename(history), hist_text, items)
    parts = [a, b, c] + ([d] if d else [])
    cross = []
    sub_first = _read(j(submittal)).splitlines()[0].lower()
    for r in ra_rows(a):
        name = r["vendor"].split("(")[0].strip().lower()
        if name and name in sub_first and not r["missing_scope"] and b["result"]["deviations"]:
            cross.append(finding(
                "cross-bid-submittal",
                f"{r['bid']} ({r['vendor']}) is the fully scoped bid, but its own submittal has "
                f"{b['result']['deviations']} deviation(s) from the spec. Its price is only valid for the compliant design; "
                "get a priced revised submittal before award.",
                [src(f"{r['bid']}.txt", "Scope list"), src(os.path.basename(submittal), "Whole submittal")], 0.85))
    allf = [dict(f, specialist=p["specialist"]) for p in parts for f in p["findings"]] + [dict(f, specialist="conductor") for f in cross]
    handoff = [f for f in allf if f["needs_human"]]
    headline = []
    ra = a["result"]
    if ra["fully_scoped_bids"]:
        headline.append(f"Fully scoped bids: {', '.join(ra['fully_scoped_bids'])}.")
    else:
        headline.append("No bid covers the full RFQ scope.")
    headline.append(f"Submittal: {b['result']['deviations']} deviation(s), {b['result']['needs_review']} item(s) need review. {b['result']['recommendation']}")
    rc = c["result"]
    headline.append(f"Delivery: {rc['late']} PO(s) late, {rc['at_risk']} at risk on history, {rc['thin']} with thin float.")
    if ra.get("recommendation", {}).get("award"):
        headline.append(f"Award recommendation: {ra['recommendation']['award']} (person to confirm).")
    total_cost = round(sum(p["run_cost_usd"] for p in parts), 6)
    res = {"headline": headline, "specialists": parts, "cross_findings": cross, "human_handoff": handoff,
           "handoff_count": len(handoff), "findings_total": len(allf)}
    return envelope("conductor", package_id, [], res, t.elapsed, cost=total_cost)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Run all three procurement specialists on a data folder")
    ap.add_argument("data_dir", nargs="?", default="data")
    ap.add_argument("--json", action="store_true", help="print full JSON")
    ns = ap.parse_args(argv)
    out = run_project(ns.data_dir)
    if ns.json:
        print(json.dumps(out, indent=2))
        return
    print("\n".join(out["result"]["headline"]))
    for p in out["result"]["specialists"]:
        print(f"\n== {p['specialist']} ({p['latency_s']}s, ${p['run_cost_usd']}, {p['model']})")
        for f in p["findings"]:
            flag = " [HUMAN]" if f["needs_human"] else ""
            print(f"- ({f['confidence']}){flag} {f['statement']}")
            for s in f["sources"]:
                print(f"    src: {s['document']} {s['locator']}")
    for f in out["result"]["cross_findings"]:
        print(f"\n[conductor] ({f['confidence']}) {f['statement']}")
    print(f"\n{out['result']['handoff_count']} item(s) handed to a person.")


if __name__ == "__main__":
    main()
