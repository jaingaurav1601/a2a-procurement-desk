"""Shared result format: every answer cites sources, carries confidence, and says when a human must look."""
import time

VERSION = "0.2.0"
MODEL_RULES = "rules-v0.1 (deterministic, no LLM)"
# Findings below this confidence are handed to a person.
HUMAN_THRESHOLD = 0.75


def src(document, locator, quote=""):
    d = {"document": document, "locator": locator}
    if quote:
        d["quote"] = quote.strip()
    return d


def finding(fid, statement, sources, confidence, human_reason="", force_human=False):
    needs = force_human or confidence < HUMAN_THRESHOLD
    f = {
        "id": fid,
        "statement": statement,
        "sources": sources,
        "confidence": round(confidence, 2),
        "needs_human": bool(needs),
    }
    if needs:
        f["human_reason"] = human_reason or "Confidence below threshold; a person should confirm."
    return f


class Timer:
    def __enter__(self):
        self.t0 = time.perf_counter()
        return self

    def __exit__(self, *a):
        self.elapsed = time.perf_counter() - self.t0


def envelope(specialist, package_id, findings, result, elapsed, model=MODEL_RULES, cost=0.0):
    return {
        "specialist": specialist,
        "version": VERSION,
        "package_id": package_id,
        "findings": findings,
        "result": result,
        "model": model,
        "run_cost_usd": cost,
        "latency_s": round(elapsed, 4),
    }
