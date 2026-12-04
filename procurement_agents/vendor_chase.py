"""Vendor chaser: writes and queues follow-ups for open quotes, missing facts, late deliveries and revised submittals.
It runs on its own, but in this demo every send is SIMULATED: the message goes to a simulated outbox, nothing is emailed or
called. Contacts are never invented: the 'to' field names the vendor and says the contact is not on file, so a real send is
impossible until a real contact and a real mail connection are configured. A human advisor can read, edit or cancel any item."""
from . import gate
from .common import Timer, envelope, finding, src

STATUS = "SIMULATED SEND: queued by the chaser in a simulated outbox. No email or call is made."


def _draft(vendor, name, kind, subject, body, reason, sources):
    return {"vendor": vendor, "vendor_name": name, "kind": kind, "channel": "email (simulated)", "to": f"{name} contact (not on file)",
            "subject": subject, "body": body, "reason": reason, "sources": sources, "status": STATUS}


def chase(package_id, parts, submittal_text="", pkg_label=None):
    pkg = pkg_label or package_id
    with Timer() as t:
        bl = parts["bid_leveling"]
        names = {r["bid"]: r["vendor"] for r in bl["result"]["bids"]}
        sv = gate.vendor_of_submittal(submittal_text, bl["result"]["bids"])
        drafts = []
        for vid, name in names.items():
            hits = {h["rule"]: h for h in gate.evaluate(vid, "award", parts, sv)}
            if "G4" in hits:
                row = next(r for r in bl["result"]["bids"] if r["bid"] == vid)
                drafts.append(_draft(vid, name, "quote_clarification", f"{pkg}: please price the items missing from your quote",
                    f"Hello,\n\nThank you for your quote on {pkg}. It does not cover these RFQ scope items: {', '.join(row['missing_scope'])}. "
                    "Please confirm whether they are excluded, included in the price, or can be added, and send a price for each so we can compare on equal scope.\n\nThank you.",
                    hits["G4"]["why"], hits["G4"]["sources"]))
            if "G3" in hits:
                drafts.append(_draft(vid, name, "missing_facts", f"{pkg}: information needed for vendor pre-qualification",
                    f"Hello,\n\nTo complete pre-qualification for {pkg} we still need: {hits['G3']['why'].replace('not stated: ', '')}. Please send the supporting document.\n\nThank you.",
                    hits["G3"]["why"], hits["G3"]["sources"]))
            if "G1" in hits:
                drafts.append(_draft(vid, name, "revised_submittal", f"{pkg}: revised priced submittal needed",
                    f"Hello,\n\nOur review of your submittal found deviations from the specification: {hits['G1']['why']}. "
                    "Please send a revised submittal that complies, with the price for the compliant design, or a written request for approval of each deviation.\n\nThank you.",
                    hits["G1"]["why"], hits["G1"]["sources"]))
            if "G6" in hits:
                dr = parts["delivery_risk"]
                for p in [p for p in dr["result"]["pos"] if p["vendor"] == vid and (p["status"] in ("late", "at_risk") or p["float_days"] < 0)]:
                    drafts.append(_draft(vid, name, "delivery_date", f"{p['po']} {p['item']}: please confirm delivery date",
                        f"Hello,\n\nFor {p['po']} ({p['item']}), the quoted lead time puts delivery after our need date of {p['needed_on_site']}. "
                        "Please confirm the firm ship date, and tell us whether an expedited slot or a partial shipment is possible and at what cost.\n\nThank you.",
                        hits["G6"]["why"], [src("purchase_orders.csv", p["po"])]))
        fs = [finding(f"chase-{i}-{d['vendor']}", f"Draft {d['kind'].replace('_', ' ')} to {d['vendor_name']}: {d['subject']}", d["sources"] or [src("gate", "rules")], 0.8,
                      force_human=False) for i, d in enumerate(drafts)]
    res = {"drafts": drafts, "count": len(drafts), "sent": 0, "simulated_sent": len(drafts), "note": STATUS + " No contact details are invented."}
    return envelope("vendor_chase", package_id, fs, res, t.elapsed)
