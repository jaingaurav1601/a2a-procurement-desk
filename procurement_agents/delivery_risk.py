"""Delivery risk: compare purchase order lead times with need dates and trace knock-on schedule impact."""
import csv
import io
from datetime import date, timedelta
import re

from .common import Timer, envelope, finding, src

# Float under this many days is flagged as thin.
THIN_FLOAT_DAYS = 28


def _d(s):
    return date.fromisoformat(s.strip())


def _rows(text):
    return list(csv.DictReader(io.StringIO(text)))


def assess(package_id, po_name, po_text, sched_name, sched_text):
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
            rows.append({"po": po["po"], "item": po["item"], "vendor": po["vendor_id"],
                         "value_usd": float(po["value_usd"]), "order_date": po["order_date"],
                         "lead_weeks": weeks, "expected_arrival": arrive.isoformat(),
                         "needed_on_site": po["needed_on_site"], "float_days": float_days, "status": status})
            if status == "ok":
                continue
            linked = [k for k, r in tasks.items() if r.get("po") == po["po"]]
            impact_ids = sorted({d for k in linked for d in downstream(k)})
            impact = ", ".join(f"{k} {tasks[k]['name']}" for k in impact_ids)
            sources = [src(po_name, loc, f"{po['lead_note']}; order {po['order_date']}; needed {po['needed_on_site']}")]
            for k in linked:
                sources.append(src(sched_name, f"task {k}", f"{tasks[k]['name']} {tasks[k]['start']} to {tasks[k]['finish']}"))
            if status == "late":
                stmt = (f"{po['po']} {po['item']} is expected {arrive.isoformat()} ({weeks} weeks from order) "
                        f"but is needed {need.isoformat()}: {-float_days} days late.")
            else:
                stmt = (f"{po['po']} {po['item']} arrives {arrive.isoformat()}, only {float_days} days before the "
                        f"{need.isoformat()} need date.")
            if impact:
                stmt += f" Downstream work affected: {impact}."
            findings.append(finding(f"{po['po']}-{status}", stmt, sources, 0.93 if status == "late" else 0.8,
                                    "Thin float depends on how reliable the vendor's quoted lead time is." if status == "thin" else ""))
            rows[-1]["downstream"] = impact_ids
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
        order = {"late": 0, "thin": 1, "ok": 2}
        rows.sort(key=lambda r: (order[r["status"]], r["float_days"]))
        res = {"pos_checked": len(rows), "late": sum(r["status"] == "late" for r in rows),
               "thin": sum(r["status"] == "thin" for r in rows), "pos": rows,
               "assumption": "Lead time counted in calendar weeks from PO order date; delay is not modelled beyond that."}
    return envelope("delivery_risk", package_id, findings, res, t.elapsed)
