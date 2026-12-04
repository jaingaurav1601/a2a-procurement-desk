"""Lead time forecast: honest ranges from past quoted-vs-actual history, never a single guess."""
import csv
import io
import math

from .common import Timer, envelope, finding, src

MIN_SAMPLES = 8  # below this, a category range is too thin to trust


def _q(sorted_vals, p):
    """Linear-interpolated quantile."""
    if not sorted_vals:
        return None
    k = (len(sorted_vals) - 1) * p
    lo, hi = math.floor(k), math.ceil(k)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)


def load_history(text):
    out = []
    for i, r in enumerate(csv.DictReader(io.StringIO(text)), 2):
        try:
            out.append({"row": i, "record": r["record"], "category": r["category"].strip().lower(),
                        "ratio": float(r["actual_weeks"]) / float(r["quoted_weeks"])})
        except (KeyError, ValueError, ZeroDivisionError):
            continue
    return out


def category_for(item, categories):
    low = item.lower()
    for c in sorted(categories, key=len, reverse=True):
        if c in low or low in c or (c.rstrip("s") in low):
            return c
    return None


def forecast_one(hist, item, quoted_weeks, category=None):
    cats = {h["category"] for h in hist}
    cat = (category or category_for(item, cats))
    ratios = sorted(h["ratio"] for h in hist if h["category"] == cat) if cat else []
    basis = "category"
    if len(ratios) < MIN_SAMPLES:
        ratios = sorted(h["ratio"] for h in hist)
        basis = "all categories (too few records for this item)"
    if not ratios:
        return None
    p10, p50, p90 = (_q(ratios, p) * quoted_weeks for p in (0.1, 0.5, 0.9))
    return {"item": item, "category": cat, "basis": basis, "samples": len(ratios), "quoted_weeks": quoted_weeks,
            "p10_weeks": round(p10, 1), "p50_weeks": round(p50, 1), "p90_weeks": round(p90, 1)}


def forecast(package_id, hist_name, hist_text, items):
    """items: list of {item, quoted_weeks, category?}."""
    with Timer() as t:
        hist = load_history(hist_text)
        findings, rows = [], []
        for it in items:
            r = forecast_one(hist, it["item"], float(it["quoted_weeks"]), it.get("category"))
            if r is None:
                findings.append(finding(f"lt-{it['item']}", f"No history to forecast {it['item']}.",
                                        [src(hist_name, "whole file")], 0.3, "History file empty or unreadable.", True))
                continue
            rows.append(r)
            spread = (r["p90_weeks"] - r["p10_weeks"]) / max(r["quoted_weeks"], 1)
            conf = 0.85 if r["basis"] == "category" and r["samples"] >= 20 else 0.7 if r["basis"] == "category" else 0.5
            msg = (f"{it['item']}: quoted {r['quoted_weeks']:g} weeks, history suggests {r['p10_weeks']} to {r['p90_weeks']} weeks "
                   f"(median {r['p50_weeks']}) from {r['samples']} records ({r['basis']}).")
            drift = r["p50_weeks"] - r["quoted_weeks"]
            if drift > 0.5:
                msg += f" Typical slip is {drift:.1f} weeks over the quote."
            findings.append(finding(f"lt-{it['item']}", msg,
                                    [src(hist_name, f"{r['samples']} records, category {r['category'] or 'all'}")], conf,
                                    "Few matching records; range is wide and not category specific." if conf < 0.75 else ""))
        res = {"forecasts": rows, "method": "Empirical 10th/50th/90th percentile of actual/quoted ratio, scaled to the quote.",
               "limit": "Ranges describe the history file supplied. They do not model the specific vendor, season or market."}
    return envelope("lead_time_forecast", package_id, findings, res, t.elapsed)
