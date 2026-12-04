"""Spec vs submittal: check each spec clause against the submittal and cite both sides."""
import re

from .common import Timer, envelope, finding, src

CLAUSE = re.compile(r"^\s*(\d+(?:\.\d+){2,})\s+(.+?)\s*$")
ITEM = re.compile(r"^\s*(\d+)[.)]\s+(.+?)\s*$")


def parse_spec(text):
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        m = CLAUSE.match(line)
        if m:
            out.append({"clause": m.group(1), "text": m.group(2), "line": i})
    return out


def parse_submittal(text):
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        m = ITEM.match(line)
        if m:
            out.append({"item": m.group(1), "text": m.group(2), "line": i})
    return out


def _find(items, *words):
    for it in items:
        low = it["text"].lower()
        if all(w in low for w in words):
            return it
    return None


def _material(t):
    t = t.lower()
    if "copper" in t:
        return "copper"
    if re.search(r"alumin", t):
        return "aluminum"
    return None


def _num(pattern, t):
    m = re.search(pattern, t, re.I)
    return float(m.group(1)) if m else None


def _topic(text):
    t = text.lower()
    if "bus" in t and _material(t) is not None or ("main bus" in t):
        return "bus"
    if "short-circuit" in t or "short circuit" in t or re.search(r"\bka\b", t):
        return "sccr"
    if "ground-fault" in t or "ground fault" in t:
        return "ground_fault"
    if "meter" in t:
        return "metering"
    if "nema" in t or "enclosure" in t:
        return "enclosure"
    if "seismic" in t:
        return "seismic"
    if "witness" in t or "factory test" in t:
        return "witness"
    if "breaker" in t:
        return "breaker"
    if "voltage" in t:
        return "voltage"
    return "other"


def _check(topic, sp, sub):
    """Returns (status, statement, confidence, human_reason). status: ok | deviation | unclear."""
    s, u = sp["text"], sub["text"]
    sl, ul = s.lower(), u.lower()
    if topic == "bus":
        a, b = _material(s), _material(u)
        if a and b and a != b:
            return "deviation", f"Main bus material is {b} in the submittal but the spec requires {a}.", 0.97, ""
        if a and b:
            return "ok", f"Main bus material matches ({a}).", 0.95, ""
    if topic == "sccr":
        need, got = _num(r"(\d+(?:\.\d+)?)\s*kA", s), _num(r"(\d+(?:\.\d+)?)\s*kA", u)
        if need is not None and got is not None:
            if got < need:
                return "deviation", f"Short-circuit rating {got:g}kA is below the {need:g}kA minimum.", 0.97, ""
            return "ok", f"Short-circuit rating {got:g}kA meets the {need:g}kA minimum.", 0.95, ""
    if topic == "ground_fault":
        wants_feeders = "feeder" in sl
        if wants_feeders and ("main only" in ul or ("feeder" not in ul and "main" in ul)):
            return "deviation", "Ground-fault protection is offered on the main only; the spec requires it on feeders at or above the stated rating too.", 0.93, ""
        if wants_feeders and "feeder" in ul:
            return "ok", "Ground-fault protection covers feeders as required.", 0.8, ""
    if topic == "metering":
        need, got = _num(r"class\s*(\d+(?:\.\d+)?)", s), _num(r"class\s*(\d+(?:\.\d+)?)", u)
        if need is not None and got is not None:
            if got > need:
                return "deviation", f"Metering accuracy is class {got:g}; the spec requires class {need:g} or better (lower is more accurate).", 0.96, ""
            return "ok", f"Metering class {got:g} meets class {need:g}.", 0.95, ""
    if topic == "enclosure":
        n_s = re.search(r"nema\s*(\w+)", sl); n_u = re.search(r"nema\s*(\w+)", ul)
        if n_s and n_u and n_s.group(1) != n_u.group(1):
            return "deviation", f"Enclosure is NEMA {n_u.group(1).upper()}; spec requires NEMA {n_s.group(1).upper()}.", 0.95, ""
        if "front-accessible" in sl or "front accessible" in sl:
            if "rear" in ul:
                return "unclear", "Submittal adds rear access where the spec calls for front-accessible equipment. Rear access can change room clearances and layout.", 0.6, "Needs an engineer to confirm the electrical room can take rear access."
            return "ok", "Enclosure type and access match.", 0.85, ""
    if topic == "seismic":
        zs = re.search(r"zone\s*(\d)", sl); zu = re.search(r"zone\s*(\d)", ul)
        if zs and zu:
            if int(zu.group(1)) < int(zs.group(1)):
                return "deviation", f"Seismic certification is Zone {zu.group(1)}, below the required zone {zs.group(1)}.", 0.95, ""
            return "ok", f"Seismic certification Zone {zu.group(1)} meets the requirement (Zone 4 equivalent).", 0.9, ""
        if "category d" in sl and zu and int(zu.group(1)) >= 4:
            return "ok", "Seismic Zone 4 matches Design Category D equivalence as the spec states.", 0.85, ""
    if topic == "witness":
        n = _num(r"(\d+)\s*attendee", u)
        if "offer" in ul or "witness" in ul:
            extra = f" Attendance is limited to {int(n)}; the spec sets no limit, so ask whether that suits the owner and engineer." if n else ""
            return ("unclear" if n else "ok"), "Factory witness test is offered." + extra, (0.7 if n else 0.9), ("Attendance limit is a commercial point for the owner." if n else "")
    if topic == "breaker":
        a, b = _num(r"(\d{3,5})\s*A\b", s), _num(r"(\d{3,5})\s*A\b", u)
        if a is not None and b is not None and a != b:
            return "deviation", f"Breaker rating {b:g}A differs from the specified {a:g}A.", 0.9, ""
        if a is not None and b is not None:
            return "ok", f"Breaker rating {b:g}A matches.", 0.9, ""
    return "unclear", "A related submittal line exists but could not be compared automatically.", 0.5, "Automatic check could not decide; compare by hand."


def check(package_id, spec_name, spec_text, sub_name, sub_text):
    with Timer() as t:
        spec = parse_spec(spec_text)
        sub = parse_submittal(sub_text)
        findings, rows = [], []
        for sp in spec:
            topic = _topic(sp["text"])
            # Breaker clause and ground-fault clause can share words, so pick by topic keywords.
            kw = {"bus": ("bus",), "sccr": ("short-circuit",), "ground_fault": ("ground-fault",),
                  "metering": ("meter",), "enclosure": ("nema",), "seismic": ("seismic",),
                  "witness": ("witness",), "breaker": ("breaker",), "voltage": ("voltage",)}.get(topic)
            match = None
            if kw:
                match = _find(sub, *kw)
                if match is None and topic == "sccr":
                    match = _find(sub, "ka")
                if match is None and topic == "enclosure":
                    match = _find(sub, "enclosure")
                if match is None and topic == "witness":
                    match = _find(sub, "factory")
            sp_src = src(spec_name, f"clause {sp['clause']}", sp["text"])
            if match is None:
                rows.append({"clause": sp["clause"], "topic": topic, "status": "not_addressed"})
                findings.append(finding(
                    f"spec-{sp['clause']}",
                    f"Clause {sp['clause']} is not addressed in the submittal.",
                    [sp_src], 0.85, "Submittal is silent on a spec requirement.", force_human=True))
                continue
            status, stmt, conf, why = _check(topic, sp, match)
            sub_src = src(sub_name, f"item {match['item']}", match["text"])
            rows.append({"clause": sp["clause"], "topic": topic, "status": status, "submittal_item": match["item"]})
            if status != "ok":
                findings.append(finding(f"spec-{sp['clause']}", stmt, [sp_src, sub_src], conf, why,
                                        force_human=(status == "unclear")))
        dev = [r for r in rows if r["status"] == "deviation"]
        res = {"clauses_checked": len(rows),
               "compliant": sum(r["status"] == "ok" for r in rows),
               "deviations": len(dev),
               "needs_review": sum(r["status"] in ("unclear", "not_addressed") for r in rows),
               "clauses": rows,
               "recommendation": "Do not approve as submitted." if dev else "No hard deviations found; review the flagged items."}
    return envelope("spec_compliance", package_id, findings, res, t.elapsed)
