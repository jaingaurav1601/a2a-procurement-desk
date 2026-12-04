"""Vendor pre-qualification: check each vendor's own stated facts against buyer criteria.
Never invents a vendor or a fact. A missing or 'not stated' value is 'unverified' and goes to a person."""
from .common import Timer, envelope, finding, src
from .criteria import judge, parse_blocks, parse_requirements


def prequal(package_id, req_name, req_text, vendor_docs):
    """vendor_docs: {doc_name: text}. Each text starts with 'VENDOR <id>: <name>'."""
    with Timer() as t:
        reqs = parse_requirements(req_text, "criterion")
        findings, rows = [], []
        for doc, text in vendor_docs.items():
            blocks = parse_blocks(text, "VENDOR ")
            if not blocks:
                findings.append(finding(f"prequal-{doc}-unreadable", f"{doc}: no 'VENDOR <id>:' header found, so nothing was checked.",
                                        [src(doc, "line 1")], 0.5, "Document is not in the expected format."))
                continue
            b = blocks[0]
            row = {"vendor": b["id"], "name": b["title"], "passed": 0, "failed": [], "unverified": [], "checks": []}
            for r in reqs:
                f = b["fields"].get(r["label"].lower())
                have = f[1] if f else None
                verdict = judge(r["op"], r["value"], have)
                want = "yes" if r["op"] == "yes" else f"{r['op']} {r['value']}"
                row["checks"].append({"criterion": r["label"], "required": want, "stated": have or "not in document", "verdict": verdict})
                if verdict == "pass":
                    row["passed"] += 1
                elif verdict == "fail":
                    row["failed"].append(r["label"])
                    findings.append(finding(
                        f"prequal-{b['id']}-fail-{r['row']}",
                        f"{b['id']} ({b['title']}) does not meet '{r['label']}': requires {want}, document states {have}.",
                        [src(doc, f"line {f[2]}", f[3]), src(req_name, f"row {r['row']}", r["label"])], 0.9))
                else:
                    row["unverified"].append(r["label"])
                    findings.append(finding(
                        f"prequal-{b['id']}-unverified-{r['row']}",
                        f"{b['id']} ({b['title']}): '{r['label']}' is not stated, so it cannot be checked against {want}.",
                        [src(doc, f"line {f[2]}" if f else "whole document", f[3] if f else ""), src(req_name, f"row {r['row']}", r["label"])],
                        0.6, "The vendor did not supply this fact. Ask for it before relying on the vendor."))
            row["status"] = "fails" if row["failed"] else ("incomplete" if row["unverified"] else "qualified")
            rows.append(row)
    res = {"criteria": len(reqs), "vendors": rows,
           "qualified": [r["vendor"] for r in rows if r["status"] == "qualified"],
           "note": "Checks only what each vendor's own document states. It does not look vendors up or verify claims externally."}
    return envelope("vendor_prequal", package_id, findings, res, t.elapsed)
