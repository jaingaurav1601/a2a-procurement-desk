"""One JSON-in, JSON-out entry point used by the browser demo (Pyodide) and the MCP tool run_workflow.
Input keys (all text): scope, bids {name: text}, spec, submittal, pos, schedule, history?, vendors {name: text}?, prequal_req?,
catalog?, catalog_req?, package_id?, action? ('award' or 'payment'), amount_usd?"""
import json

from . import workflow


def docs_from(inp):
    need = ["scope", "bids", "spec", "submittal", "pos", "schedule"]
    missing = [k for k in need if not inp.get(k)]
    if missing:
        raise ValueError("missing input: " + ", ".join(missing))
    return {
        "package_id": inp.get("package_id") or "PKG-USER",
        "scope": ("rfq_scope.csv", inp["scope"]),
        "bids": dict(inp["bids"]),
        "spec": ("spec.txt", inp["spec"]),
        "submittal": ("submittal.txt", inp["submittal"]),
        "pos": ("purchase_orders.csv", inp["pos"]),
        "schedule": ("schedule.csv", inp["schedule"]),
        "history": ("lead_time_history.csv", inp.get("history") or None),
        "vendors": dict(inp.get("vendors") or {}),
        "prequal_req": ("prequal_requirements.csv", inp.get("prequal_req") or None),
        "catalog": ("catalog.txt", inp.get("catalog") or None),
        "catalog_req": ("catalog_requirements.csv", inp.get("catalog_req") or None),
    }


def run(inp):
    return workflow.run(docs_from(inp), inp.get("action") or "award", inp.get("amount_usd"), inp.get("candidate"))


def run_json(s):
    try:
        return json.dumps(run(json.loads(s)))
    except Exception as e:  # return the error to the page instead of crashing
        return json.dumps({"error": str(e)})


def advise_json(result_json, advisor, comment, override=""):
    """Advisor seat for the browser demo: add a comment or override to the audit trail. Never changes the original verdict."""
    res = json.loads(result_json)
    workflow.advise(res, advisor or "advisor", comment or "(no comment)", override or None)
    return json.dumps(res)
