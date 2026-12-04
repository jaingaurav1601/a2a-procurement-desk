"""Minimal MCP server (JSON-RPC 2.0 over stdio, newline-delimited). Standard library only.

Tools: level_bids, check_submittal, assess_delivery_risk, forecast_lead_time, check_vendors, find_products, run_project, run_workflow, gate_check.
Each tool takes file contents inline or a path to a file.
"""
import json
import sys

from . import bid_leveling, conductor, delivery_risk, gate, lead_time, product_discovery, spec_compliance, vendor_prequal, webapi, workflow

PROTOCOL = "2024-11-05"


def _txt(args, key):
    if args.get(key + "_text") is not None:
        return args[key + "_text"]
    if args.get(key + "_path"):
        with open(args[key + "_path"], encoding="utf-8") as f:
            return f.read()
    raise ValueError(f"give {key}_text or {key}_path")


def _schema(*keys):
    props = {"package_id": {"type": "string"}}
    for k in keys:
        props[k + "_text"] = {"type": "string", "description": f"Contents of {k}"}
        props[k + "_path"] = {"type": "string", "description": f"Path to {k}"}
    return {"type": "object", "properties": props}


def t_level(a):
    bids = a.get("bids") or {}
    if a.get("bids_dir"):
        import os
        bids = {f[:-4]: open(os.path.join(a["bids_dir"], f), encoding="utf-8").read()
                for f in sorted(os.listdir(a["bids_dir"])) if f.endswith(".txt")}
    return bid_leveling.level(a.get("package_id", "PKG"), _txt(a, "scope"), bids)


def t_spec(a):
    return spec_compliance.check(a.get("package_id", "PKG"), a.get("spec_name", "spec"), _txt(a, "spec"),
                                 a.get("submittal_name", "submittal"), _txt(a, "submittal"))


def t_risk(a):
    return delivery_risk.assess(a.get("package_id", "PKG"), "purchase_orders.csv", _txt(a, "pos"),
                                "schedule.csv", _txt(a, "schedule"))


def t_forecast(a):
    return lead_time.forecast(a.get("package_id", "PKG"), "history.csv", _txt(a, "history"), a["items"])


def t_project(a):
    return conductor.run_project(a["data_dir"], a.get("package_id", "PKG"))


def t_vendors(a):
    return vendor_prequal.prequal(a.get("package_id", "PKG"), "requirements", _txt(a, "requirements"), a["vendors"])


def t_products(a):
    return product_discovery.discover(a.get("package_id", "PKG"), "requirements", _txt(a, "requirements"), "catalog", _txt(a, "catalog"))


def t_workflow(a):
    if a.get("data_dir"):
        return workflow.run(conductor.load_docs(a["data_dir"], a.get("package_id", "PKG-SWGR-480")), a.get("action", "award"), a.get("amount_usd"))
    return webapi.run(a)


def t_gate(a):
    res = workflow.run(conductor.load_docs(a["data_dir"], a.get("package_id", "PKG-SWGR-480")), a.get("action", "award"), a.get("amount_usd"), a.get("vendor"))
    return res["gate"]


TOOLS = {
    "level_bids": ("Level bids against the RFQ scope. Give scope_text/path (CSV scope_id,description) and bids {name: text} or bids_dir.",
                   {"type": "object", "properties": {"package_id": {"type": "string"}, "scope_text": {"type": "string"},
                    "scope_path": {"type": "string"}, "bids": {"type": "object"}, "bids_dir": {"type": "string"}}}, t_level),
    "check_submittal": ("Check a submittal against a spec section. Every finding cites both documents.", _schema("spec", "submittal"), t_spec),
    "assess_delivery_risk": ("Compare PO lead times with need dates and trace schedule impact.", _schema("pos", "schedule"), t_risk),
    "forecast_lead_time": ("Forecast delivery ranges (P10/P50/P90 weeks) from a quoted-vs-actual history CSV. items: [{item, quoted_weeks, category?}].",
                           {"type": "object", "properties": {"package_id": {"type": "string"}, "history_text": {"type": "string"},
                            "history_path": {"type": "string"}, "items": {"type": "array"}}}, t_forecast),
    "check_vendors": ("Pre-qualify vendors against criteria. vendors {name: text}; requirements_text/path CSV criterion,op,value. Missing facts are 'unverified', never guessed.",
                      {"type": "object", "properties": {"package_id": {"type": "string"}, "vendors": {"type": "object"}, "requirements_text": {"type": "string"}, "requirements_path": {"type": "string"}}}, t_vendors),
    "find_products": ("Match required parameters to products in a supplied catalog. Never names a product outside the catalog.",
                      {"type": "object", "properties": {"package_id": {"type": "string"}, "catalog_text": {"type": "string"}, "catalog_path": {"type": "string"}, "requirements_text": {"type": "string"}, "requirements_path": {"type": "string"}}}, t_products),
    "run_workflow": ("Full workflow: bid leveling, spec check, prequal, product match, forecast, delivery risk, debate, gate (PASS/HOLD/REVIEW), vendor chase (simulated sends), audit trail. Give data_dir, or inline texts (scope, bids, spec, submittal, pos, schedule, ...).",
                     {"type": "object", "properties": {"data_dir": {"type": "string"}, "package_id": {"type": "string"}, "action": {"type": "string", "enum": ["award", "payment"]}, "amount_usd": {"type": "number"}}}, t_workflow),
    "gate_check": ("Check before money moves: PASS / HOLD / REVIEW for an award or payment to a vendor, with rule IDs and sources.",
                   {"type": "object", "properties": {"data_dir": {"type": "string"}, "vendor": {"type": "string"}, "action": {"type": "string", "enum": ["award", "payment"]}, "amount_usd": {"type": "number"}}, "required": ["data_dir"]}, t_gate),
    "run_project": ("Run the specialists on a data folder and return one answer with the cross-findings.",
                    {"type": "object", "properties": {"data_dir": {"type": "string"}, "package_id": {"type": "string"}},
                     "required": ["data_dir"]}, t_project),
}


def handle(msg):
    mid, method = msg.get("id"), msg.get("method")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": PROTOCOL, "capabilities": {"tools": {}},
            "serverInfo": {"name": "a2a-procurement-desk", "version": "0.2.0"}}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": [
            {"name": n, "description": d, "inputSchema": s} for n, (d, s, _) in TOOLS.items()]}}
    if method == "tools/call":
        p = msg.get("params", {})
        name = p.get("name")
        if name not in TOOLS:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": f"unknown tool {name}"}}
        try:
            out = TOOLS[name][2](p.get("arguments") or {})
            return {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": json.dumps(out)}], "isError": False}}
        except Exception as e:  # report tool errors to the caller, do not crash the server
            return {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": f"error: {e}"}], "isError": True}}
    if mid is None:
        return None  # notification
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            resp = handle(json.loads(line))
        except json.JSONDecodeError:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
