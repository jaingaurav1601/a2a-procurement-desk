"""Delivery risk: compare purchase order lead times with need dates and trace knock-on schedule impact."""
import csv
import io
from datetime import date, timedelta
import re

from . import lead_time
from .common import Timer, envelope, finding, src

# Float under this many days is flagged as thin.
THIN_FLOAT_DAYS = 28


def _d(s):
    return date.fromisoformat(s.strip())


def _rows(text):
    return list(csv.DictReader(io.StringIO(text)))


def _actions(status, row, impact_n):
    """Plain suggestions a buyer can choose from. They are options, not decisions."""
    a = []
    if status == "late":
        gap = -row["float_days"]
        a.append(f"ask {row['vendor']} for an expedited slot or partial shipment to recover {gap} days")
        a.append("request a quote from a second source with a shorter lead time")
        a.append(f"re-baseline the need date or resequence the {impact_n} dependent task(s)" if impact_n else "re-baseline the need date if the item is not on the critical path")
    elif status == "at_risk":
        a.append(f"get {row['vendor']} to confirm the lead time in writing and agree a delivery-date remedy")
        a.append("pre-qualify a backup supplier in case of slippage")
    else:
        a.append(f"confirm the ship date with {row['vendor']} and keep the float of {row['float_days']} days protected")
    return a


def assess(package_id, po_name, po_text, sched_name, sched_text, hist_name=None, hist_text=None):
    with Timer() as t:
        pos = _rows(po_text)
        tasks = {r["task_id"]: r for r in _rows(sched_text)}
        # successors map for impact tracing
        succ = {k: [] for k in tasks}
        for k, r in tasks.items():
            for p in [x.strip() for x in (r.get("predecessors") or "").split(",") if x.strip()]:
                succ.setdefault(p, []).append(k)

        def downstream(start):
            seen, stack = [], [start]
            while stack:
                for n in succ.get(stack.pop(), []):
                    if n not in seen:
                        seen.append(n); stack.append(n)
            return seen

        hist = lead_time.load_history(hist_text) if hist_text else []
        findings, rows = [], []
        for i, po in enumerate(pos, 2):
            m = re.search(r"(\d+)", po["lead_note"])
            weeks = int(m.group(1)) if m else None
            loc = f"row {i} ({po['po']})"
            if weeks is None:
                findings.append(finding(f"{po['po']}-nolead", f"{po['po']} {po['item']} has no readable lead time.",
                                        [src(po_name, loc, po["lead_note"])], 0.6, "Lead time missing.", True))
                continue
            order, need = _d(po["order_date"]), _d(po["needed_on_site"])
            arrive = order + timedelta(weeks=weeks)
            float_days = (need - arrive).days
            status = "late" if float_days < 0 else "thin" if float_days < THIN_FLOAT_DAYS else "ok"
            fc = lead_time.forecast_one(hist, po["item"], weeks) if hist else None
            p90_float = None
            if fc:
                p90_float = (need - (order + timedelta(weeks=fc["p90_weeks"]))).days
                if status == "ok" and p90_float < 0:
                    status = "at_risk"
            rows.append({"po": po["po"], "item": po["item"], "vendor": po["vendor_id"],
                         "value_usd": float(po["value_usd"]), "order_date": po["order_date"],
                         "lead_weeks": weeks, "expected_arrival": arrive.isoformat(),
                         "needed_on_site": po["needed_on_site"], "float_days": float_days, "status": status,
                         "p50_arrival": (order + timedelta(weeks=fc["p50_weeks"])).isoformat() if fc else None,
                         "p90_arrival": (order + timedelta(weeks=fc["p90_weeks"])).isoformat() if fc else None,
                         "p90_float_days": p90_float})
            if status == "ok":
                continue
            linked = [k for k, r in tasks.items() if r.get("po") == po["po"]]
            impact_ids = sorted({d for k in linked for d in downstream(k)})
            impact_n = len(impact_ids)
            impact = ", ".join(f"{k} {tasks[k]['name']}" for k in impact_ids)
            sources = [src(po_name, loc, f"{po['lead_note']}; order {po['order_date']}; needed {po['needed_on_site']}")]
            for k in linked:
                sources.append(src(sched_name, f"task {k}", f"{tasks[k]['name']} {tasks[k]['start']} to {tasks[k]['finish']}"))
            if status == "at_risk":
                stmt = (f"{po['po']} {po['item']} meets the date on its quote ({arrive.isoformat()}), but history says a late-end "
                        f"arrival of {rows[-1]['p90_arrival']} is plausible, {-p90_float} days after the {need.isoformat()} need date "
                        f"(10% chance or more of slipping that far, from {fc['samples']} records).")
            elif status == "late":
                stmt = (f"{po['po']} {po['item']} is expected {arrive.isoformat()} ({weeks} weeks from order) "
                        f"but is needed {need.isoformat()}: {-float_days} days late.")
            else:
                stmt = (f"{po['po']} {po['item']} arrives {arrive.isoformat()}, only {float_days} days before the "
                        f"{need.isoformat()} need date.")
            if impact:
                stmt += f" Downstream work affected: {impact}."
            rows[-1]["downstream"] = impact_ids
            rows[-1]["priority_score"] = round(max(-float_days, -(p90_float or 0), 0) * (1 + impact_n) + (5 if status == "thin" else 0), 1)
            rows[-1]["suggested_actions"] = _actions(status, rows[-1], impact_n)
            stmt += " Suggested: " + rows[-1]["suggested_actions"][0] + "."
            if status == "at_risk":
                sources.append(src("lead_time_history.csv" if not hist_name else hist_name, f"{fc['samples']} records, p90"))
            findings.append(finding(f"{po['po']}-{status}", stmt, sources,
                                    0.93 if status == "late" else 0.72 if status == "at_risk" else 0.8,
                                    "Depends on how reliable the quoted lead time and the history are." if status in ("thin", "at_risk") else ""))
        # Check planned schedule against implied dates (delivery task finishing before the lead time allows)
        for k, r in tasks.items():
            if r.get("po"):
                po = next((p for p in pos if p["po"] == r["po"]), None)
                m = re.search(r"(\d+)", po["lead_note"]) if po else None
                if po and m and r["name"].lower().startswith(("transformer delivery", "generators delivery")):
                    implied = _d(po["order_date"]) + timedelta(weeks=int(m.group(1)))
                    if implied > _d(r["finish"]):
                        findings.append(finding(
                            f"sched-{k}", f"Schedule task {k} ({r['name']}) finishes {r['finish']}, but the PO lead time implies {implied.isoformat()}. The schedule is optimistic.",
                            [src(sched_name, f"task {k}", f"finish {r['finish']}"), src(po_name, po["po"], po["lead_note"])], 0.9))
        order = {"late": 0, "at_risk": 1, "thin": 2, "ok": 3}
        rows.sort(key=lambda r: (order[r["status"]], -r.get("priority_score", 0), r["float_days"]))
        ranked = [r["po"] for r in rows if r["status"] != "ok"]
        res = {"pos_checked": len(rows), "late": sum(r["status"] == "late" for r in rows),
               "thin": sum(r["status"] == "thin" for r in rows),
               "at_risk": sum(r["status"] == "at_risk" for r in rows), "ranking": ranked, "pos": rows,
               "assumption": "Lead time counted in calendar weeks from PO order date; delay is not modelled beyond that."}
    return envelope("delivery_risk", package_id, findings, res, t.elapsed)
