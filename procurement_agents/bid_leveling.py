"""Bid leveling: put bids for one package on the same scope and surface what is missing or conditional."""
import csv
import io
import re

from .common import Timer, envelope, finding, src

SCOPE_LINE = re.compile(r"^\s*[-*]?\s*([A-Za-z]{0,3}\d+)\s*[:.)]\s*(.+?)\s*$")
EXCL_LINE = re.compile(r"^\s*[-*]\s*(.+?)\s*$")
ID_IN_TEXT = re.compile(r"\(([A-Za-z]{0,3}\d+)\)")

# Commercial terms that change the real price or schedule, with a short plain label.
TERM_PATTERNS = [
    (re.compile(r"advance payment|\d+\s*%\s*(advance|deposit|down)", re.I), "advance payment", "cash flow"),
    (re.compile(r"index adjust|escalat|subject to .*(price|index)", re.I), "price escalation clause", "price"),
    (re.compile(r"contingent|conditional on|subject to receipt", re.I), "delivery contingent on buyer action", "schedule"),
    (re.compile(r"excludes? (freight|insurance|tax|duty|duties)", re.I), "price excludes freight/tax/insurance", "price"),
    (re.compile(r"limited to \d+ attendee|only \d+ attendee", re.I), "witness attendance limited", "quality"),
    (re.compile(r"by others", re.I), "work left to others", "scope"),
    (re.compile(r"valid\w*\s+(\d+)\s*days", re.I), "price validity", "price"),
]


def parse_scope_csv(text):
    rows = list(csv.DictReader(io.StringIO(text)))
    return {r["scope_id"].strip(): r["description"].strip() for r in rows}


def parse_bid(name, text):
    bid = {"bid": name, "vendor": "", "price_usd": None, "lead_weeks": None,
           "included": {}, "excluded": [], "conditions": []}
    section = None
    for i, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip()
        s = line.strip()
        if not s:
            continue
        up = s.upper()
        if up.startswith("BID "):
            m = re.match(r"BID\s+[^:]+:\s*(.+)", s, re.I)
            bid["vendor"] = m.group(1).strip() if m else s
            continue
        m = re.search(r"total price.*?:\s*\$?([\d,\.]+)", s, re.I)
        if m:
            bid["price_usd"] = float(m.group(1).replace(",", ""))
            continue
        m = re.search(r"lead time.*?:\s*(\d+)\s*weeks", s, re.I)
        if m:
            bid["lead_weeks"] = int(m.group(1))
            continue
        if up.startswith("SCOPE INCLUDED"):
            section = "inc"; continue
        if up.startswith("EXCLUSIONS"):
            section = "exc"; continue
        if up.startswith("COMMERCIAL"):
            section = "com"; continue
        if section == "inc":
            m = SCOPE_LINE.match(line)
            if m:
                bid["included"][m.group(1)] = {"text": m.group(2), "line": i}
        elif section == "exc":
            m = EXCL_LINE.match(line)
            if m and not re.match(r"none", m.group(1), re.I):
                ids = ID_IN_TEXT.findall(m.group(1))
                bid["excluded"].append({"text": m.group(1), "ids": ids, "line": i})
        elif section == "com":
            m = EXCL_LINE.match(line)
            if m:
                bid["conditions"].append({"text": m.group(1), "line": i})
    return bid


def _recommend(rows, findings, scope):
    """Award recommendation with reasons. Never picks on price alone and never prices the gaps."""
    priced = [r for r in rows if r["price_usd"] is not None]
    if not priced:
        return {"award": None, "reasons": [], "finding": None}
    full = [r for r in priced if not r["missing_scope"]]
    lowest = min(priced, key=lambda r: r["price_usd"])
    flagged = lambda r: [t for t in r["terms"] if t["impact"] in ("price", "schedule", "cash flow") and t["term"] != "price validity"]
    sources = [src(f"{r['bid']}.txt", "Total price and scope list") for r in priced]
    if not full:
        names = ", ".join(r["bid"] for r in priced)
        reasons = ["No bid covers the full RFQ scope.",
                   "Issue clarifications to all bidders for the missing items and re-level before award."]
        f = finding("award-recommendation", f"No award yet: none of {names} covers the full scope. Send a clarification round first.",
                    sources, 0.8, "Award is a person's decision; gaps cannot be priced from these bids.", force_human=True)
        return {"award": None, "reasons": reasons, "finding": f}
    best = min(full, key=lambda r: (len(flagged(r)), r["price_usd"]))
    reasons = [f"{best['bid']} covers all {best['scope_total']} scope items; no exclusions or silent gaps."]
    if lowest["bid"] != best["bid"]:
        prem = (best["price_usd"] / lowest["price_usd"] - 1) * 100
        reasons.append(f"It costs {prem:.1f}% more than the lowest quote ({lowest['bid']}, ${lowest['price_usd']:,.0f}), "
                       f"which covers only {lowest['scope_covered']}/{lowest['scope_total']} items. The premium is not a like-for-like gap because the missing items were not priced.")
    if len(full) > 1:
        reasons.append(f"{len(full)} bids cover the full scope; ranked by fewest price/schedule/cash-flow conditions, then price.")
    for t in flagged(best):
        reasons.append(f"Negotiate before award: {t['term']} ({t['text']}).")
    ranking = sorted(priced, key=lambda r: (len(r["missing_scope"]), len(flagged(r)), r["price_usd"]))
    f = finding("award-recommendation",
                f"Recommend {best['bid']} ({best['vendor']}) subject to negotiating its conditions. " + " ".join(reasons[1:2]),
                sources, 0.8, "Award is a person's decision; confirm conditions and the unpriced scope of cheaper bids.", force_human=True)
    return {"award": best["bid"], "reasons": reasons, "ranking": [r["bid"] for r in ranking], "finding": f}


def level(package_id, scope_csv, bids):
    """bids: {name: text}. Returns an envelope dict."""
    with Timer() as t:
        scope = parse_scope_csv(scope_csv)
        parsed = {n: parse_bid(n, txt) for n, txt in bids.items()}
        findings, rows = [], []
        for name, b in parsed.items():
            doc = f"{name}.txt"
            missing = [sid for sid in scope if sid not in b["included"]]
            excl_ids = {x for e in b["excluded"] for x in e["ids"]}
            explicit = [s for s in missing if s in excl_ids]
            silent = [s for s in missing if s not in excl_ids]
            cov = (len(scope) - len(missing)) / len(scope) if scope else 1.0
            row = {"bid": name, "vendor": b["vendor"], "price_usd": b["price_usd"],
                   "lead_weeks": b["lead_weeks"], "scope_covered": len(scope) - len(missing),
                   "scope_total": len(scope), "coverage_pct": round(cov * 100, 1),
                   "missing_scope": missing,
                   "terms": []}
            for sid in explicit:
                ex = next(e for e in b["excluded"] if sid in e["ids"])
                findings.append(finding(
                    f"{name}-excl-{sid}",
                    f"{b['vendor']} excludes {sid} ({scope[sid]}). Price is not comparable until this is priced.",
                    [src(doc, f"line {ex['line']} (Exclusions)", ex["text"]),
                     src("rfq_scope.csv", sid, scope[sid])], 0.95))
            for sid in silent:
                findings.append(finding(
                    f"{name}-silent-{sid}",
                    f"{b['vendor']} does not mention {sid} ({scope[sid]}), neither included nor excluded. Ask in an RFI.",
                    [src(doc, "Scope included list (absent)"), src("rfq_scope.csv", sid, scope[sid])],
                    0.7, "Silent omission: the bidder may have forgotten it or priced it elsewhere."))
            for c in b["conditions"]:
                for pat, label, impact in TERM_PATTERNS:
                    if pat.search(c["text"]):
                        row["terms"].append({"term": label, "impact": impact, "text": c["text"]})
                        if label in ("price validity",):
                            continue
                        findings.append(finding(
                            f"{name}-term-{len(row['terms'])}",
                            f"{b['vendor']} commercial term affects {impact}: {label}.",
                            [src(doc, f"line {c['line']} (Commercial conditions)", c["text"])], 0.9))
                        break
            rows.append(row)
        # Fair comparison without inventing prices: rank on price, show coverage beside it.
        full = [r for r in rows if not r["missing_scope"]]
        for r in rows:
            r["comparable_as_quoted"] = not r["missing_scope"]
        priced = [r for r in rows if r["price_usd"] is not None]
        cheapest = min(priced, key=lambda r: r["price_usd"]) if priced else None
        if cheapest and cheapest["missing_scope"]:
            findings.append(finding(
                "cheapest-not-comparable",
                f"Lowest quote {cheapest['bid']} ({cheapest['vendor']}, ${cheapest['price_usd']:,.0f}) "
                f"covers {cheapest['scope_covered']}/{cheapest['scope_total']} scope items. "
                "It is not the lowest price for the full scope. No unit prices were given, so the gap cannot be priced here.",
                [src(f"{cheapest['bid']}.txt", "Total price and scope list")], 0.9))
        recommendation = _recommend(rows, findings, scope)
        if recommendation["finding"]:
            findings.append(recommendation["finding"])
        summary = {
            "recommendation": {k: v for k, v in recommendation.items() if k != "finding"},
            "scope_items": len(scope),
            "bids": rows,
            "fully_scoped_bids": [r["bid"] for r in full],
            "lowest_fully_scoped": (min(full, key=lambda r: r["price_usd"])["bid"]
                                    if full and all(r["price_usd"] for r in full) else None),
            "note": "Scope gaps are not priced: bids carry no unit prices, so adjustments would be guesses.",
        }
    return envelope("bid_leveling", package_id, findings, summary, t.elapsed)
