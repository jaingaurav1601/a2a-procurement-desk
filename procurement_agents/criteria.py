"""Shared helpers: parse 'Label: value' lines and test a value against a requirement without guessing."""
import csv
import io
import re

NOT_STATED = {"", "not stated", "n/a", "na", "unknown", "none stated", "-"}


def parse_blocks(text, header):
    """Split text into blocks that start with a line beginning with `header` (e.g. 'PRODUCT ' or 'VENDOR ').
    Returns [{id, title, fields: {label_lower: (label, value, line_no, raw_line)}}]."""
    blocks, cur = [], None
    for n, line in enumerate(text.splitlines(), 1):
        if line.startswith(header):
            head = line[len(header):]
            bid, _, title = head.partition(":")
            cur = {"id": bid.strip(), "title": title.strip(), "fields": {}, "line": n}
            blocks.append(cur)
        elif cur is not None and ":" in line and not line.startswith(" "):
            k, _, v = line.partition(":")
            cur["fields"][k.strip().lower()] = (k.strip(), v.strip(), n, line.strip())
    return blocks


def parse_requirements(text, key):
    out = []
    for i, r in enumerate(csv.DictReader(io.StringIO(text)), 2):
        if r.get(key):
            out.append({"row": i, "label": r[key].strip(), "op": (r.get("op") or "").strip(),
                        "value": (r.get("value") or "").strip(), "why": (r.get("why") or "").strip()})
    return out


def num(s):
    m = re.search(r"-?\d[\d,]*\.?\d*", s or "")
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


def judge(op, want, have):
    """Return 'pass', 'fail' or 'unknown'. Unknown means the document does not state a usable value."""
    if have is None or have.strip().lower() in NOT_STATED:
        return "unknown"
    h = have.strip().lower()
    if op == "yes":
        if h in ("yes", "y", "true"):
            return "pass"
        if h in ("no", "n", "false"):
            return "fail"
        return "unknown"
    if op == "=":
        w = want.strip().lower()
        return "pass" if h == w or (w in h and len(w) > 2) else "fail"
    hn, wn = num(have), num(want)
    if hn is None or wn is None:
        return "unknown"
    ok = {">=": hn >= wn, "<=": hn <= wn, ">": hn > wn, "<": hn < wn}.get(op)
    if ok is None:
        return "unknown"
    return "pass" if ok else "fail"
