"""Audit trail: a hash-chained log. Each entry includes the hash of the previous one, so edits to an earlier entry are detectable."""
import hashlib
import json
import time


def _h(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


class Audit:
    def __init__(self):
        self.entries = []

    def log(self, stage, summary, payload=None):
        prev = self.entries[-1]["hash"] if self.entries else "0" * 64
        e = {"n": len(self.entries) + 1, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "stage": stage, "summary": summary,
             "payload_sha256": _h(payload) if payload is not None else None, "prev": prev}
        e["hash"] = _h(e)
        self.entries.append(e)
        return e


def verify(entries):
    prev = "0" * 64
    for e in entries:
        body = {k: v for k, v in e.items() if k != "hash"}
        if e["prev"] != prev or _h(body) != e["hash"]:
            return False
        prev = e["hash"]
    return True
