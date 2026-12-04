"""Product discovery: match required parameters to products in a catalog the user supplies.
Searches only the supplied catalog. Never names a product that is not in it."""
from .common import Timer, envelope, finding, src
from .criteria import judge, parse_blocks, parse_requirements


def discover(package_id, req_name, req_text, catalog_name, catalog_text):
    with Timer() as t:
        reqs = parse_requirements(req_text, "parameter")
        products = parse_blocks(catalog_text, "PRODUCT ")
        rows, findings = [], []
        for p in products:
            row = {"product": p["id"], "title": p["title"], "vendor": (p["fields"].get("vendor") or ("", "", 0, ""))[1],
                   "met": 0, "unmet": [], "unknown": [], "checks": []}
            for r in reqs:
                f = p["fields"].get(r["label"].lower())
                have = f[1] if f else None
                v = judge(r["op"], r["value"], have)
                row["checks"].append({"parameter": r["label"], "required": f"{r['op']} {r['value']}", "catalog": have or "not listed", "verdict": v})
                if v == "pass":
                    row["met"] += 1
                elif v == "fail":
                    row["unmet"].append(r["label"])
                else:
                    row["unknown"].append(r["label"])
            row["score"] = round(row["met"] / len(reqs), 2) if reqs else 0
            row["status"] = "match" if not row["unmet"] and not row["unknown"] else ("possible" if not row["unmet"] else "no match")
            rows.append(row)
        rows.sort(key=lambda r: (-r["score"], len(r["unmet"])))
        for r in rows:
            p = next(b for b in products if b["id"] == r["product"])
            if r["status"] == "match":
                findings.append(finding(f"product-{r['product']}-match", f"{r['product']} ({r['title']}) meets all {len(reqs)} required parameters in the catalog.",
                                        [src(catalog_name, f"line {p['line']}", p["title"]), src(req_name, "all rows")], 0.8, force_human=True,
                                        human_reason="Catalog data is the vendor's claim. Confirm against the datasheet before specifying."))
            elif r["status"] == "possible":
                findings.append(finding(f"product-{r['product']}-possible", f"{r['product']} ({r['title']}) meets what is listed but does not state: {', '.join(r['unknown'])}.",
                                        [src(catalog_name, f"line {p['line']}", p["title"])], 0.6, "Ask the vendor for the missing parameters."))
            else:
                bad = r["unmet"][0]
                f = p["fields"].get(bad.lower())
                findings.append(finding(f"product-{r['product']}-nomatch", f"{r['product']} ({r['title']}) fails: {', '.join(r['unmet'])}.",
                                        [src(catalog_name, f"line {f[2]}" if f else f"line {p['line']}", f[3] if f else p["title"])], 0.9))
    res = {"requirements": len(reqs), "products": rows, "best": rows[0]["product"] if rows and rows[0]["status"] != "no match" else None,
           "note": "Searches only the catalog you supplied. It does not browse the web or recommend products outside it."}
    return envelope("product_discovery", package_id, findings, res, t.elapsed)
