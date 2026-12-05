# A2A Procurement Desk

Nine small agents and a conductor that take a construction equipment package from bids to a verdict: **PASS, HOLD or REVIEW before money moves**. Built for the Kaya AI Grand Challenge, Track 03 Vertical Agents.

**Try it live (no install, runs in your browser):** https://jaingaurav1601.github.io/a2a-procurement-desk/ . Load the sample or drop in your own bids, spec and purchase orders.

**Team:** Gaurav Jain and Bhavya Jain (both SnapBooks). Track 03 Vertical Agents, Professionals division.
**Demo video (1:35, real screen recording of the live demo, AI-synthesized narration):** https://youtu.be/PAnrcB83o_Y . **Slide deck:** [docs/deck.pdf](docs/deck.pdf). **Market notes:** [docs/MARKET.md](docs/MARKET.md).

## What it does

Workflow: RFQ intake, bid leveling, vendor pre-qualification, spec check, product match, lead-time forecast, delivery risk, **debate**, **gate**, **vendor chase**, audit trail.

| Agent | Question it answers |
|---|---|
| `bid_leveling` | Are the bids for the same scope? What is missing, excluded or conditional? Which one to award, and why? |
| `vendor_prequal` | Does each vendor meet the buyer's criteria (insurance, safety record, experience, references, listings)? Missing facts are "unverified", never guessed. |
| `spec_compliance` | Does the submittal meet the spec, clause by clause? |
| `product_discovery` | Which product in the catalog you supply meets the required parameters? Never names a product outside it. |
| `lead_time_forecast` | How long will each item really take? A P10/P50/P90 range from past quoted-vs-actual history. |
| `delivery_risk` | Which POs miss their need date, what slips, what could the buyer do? Ranked, with actions. |
| `debate` | Each specialist states a position (propose, object, support, condition) and the conductor resolves with fixed, listed rules. |
| `gate` | **Check before money moves.** PASS / HOLD / REVIEW for an award or a payment, with rule IDs (G1 to G7) and sources. |
| `vendor_chase` | Writes and queues follow-ups: missing scope prices, missing facts, revised submittal, delivery date confirmation. |
| `audit` | Hash-chained log of every stage and decision. Editing an earlier entry breaks the chain. |

## What is autonomous, what is simulated, what is a human

- **Automatic decisions, simulated actions:** the conductor and the gate reach a verdict by rules, with no human needed. The verdict also selects the action (PASS: release, HOLD: block and chase the fixes, REVIEW: hold the money, chase the missing fact, re-run the gate), but every action is only recorded as SIMULATED. Nothing real happens. In a real deployment the same verdict would drive real systems; that part is not built here.
- **Simulated in this repo and in the live demo:** the actions. No money moves. The vendor chaser writes messages to a simulated outbox. Nothing is emailed or called, and no vendor contact is invented (`to` says "contact not on file"). A real deployment needs a real payment system, a mail connection and real contacts, which are not part of this entry.
- **Human advisor (optional, never blocks):** an advisor can comment or override any decision after the fact (`workflow.advise`, or the Advisor seat in the demo). Each comment or override is a new audit entry. The original verdict stays on the record.
- **Rules verify every output.** Every finding carries sources (document, line or clause, short quote) and a confidence. Low-confidence findings are not silently accepted: the conservative default applies and they stay visible for an advisor.

## Shared finding schema

All nine agents return findings in one format, built by `procurement_agents/common.py` and described in `shared/schema.json`. Each finding has `id`, `statement`, `sources` (a list of `document`, `locator` and an optional short `quote`), `confidence` (0 to 1), `needs_human` and, when set, `human_reason`. Confidence below 0.75 sets `needs_human`. Every agent output is wrapped in the same envelope (specialist, package id, findings, result, elapsed time, model, cost), so the conductor, the gate and the MCP tools consume them the same way.

## Why rules verify the output

With no language model, a verdict can only come from a rule that points at a document line, so every output can be re-checked by reading the cited source. The gate never passes on no evidence: an unknown vendor, or a missing check, returns REVIEW (rules G0 and G8), not PASS.

## MCP tools read caller-given paths

The MCP tools (`data_dir`, `*_path`, `bids_dir`) open whatever file or folder the caller names, with the caller's own file permissions. Run the server only for a client you trust, or give it a data folder you control. It makes no network calls.

## Models, cost and latency

All agents are **rules-based. They call no language model.** The `model` field in every result says `rules-v0.1 (deterministic, no LLM)`. There is no model name or token count to report because no model is used.

Measured on the sample project (3 bids, 3 vendor profiles, 3 catalog products, 1 spec, 1 submittal, 4 POs, 10 tasks), Python 3.10, 50 runs: **1.7 ms** for the six specialists plus conductor, **2.4 ms** for the full workflow (debate, gate, chase, audit). Cost per run: **$0.00**. Each result reports `run_cost_usd` and `latency_s`.

An optional language-model layer (to read messy PDFs and word the debate) is a planned extension, not part of this version. If added, the rules engine would stay the verifier of every output.

## Design rules

- **Sources on every answer** and a confidence from 0 to 1.
- **Nothing made up.** Bids carry no unit prices, so scope gaps are flagged, not priced. The cheapest bid is labelled not comparable when it covers less scope. Vendors and products come only from documents you supply. A missing fact is never treated as a pass.
- **All sample data is synthetic** and marked "(fictional)". See `data/DATA.md`.

## Run it

```bash
python3 -m procurement_agents.workflow data            # full workflow, readable
python3 -m procurement_agents.workflow data --action payment
python3 -m procurement_agents.conductor data            # specialists only
python3 -m unittest discover -s tests -v                # 34 tests
python3 build_web.py                                    # rebuild the browser bundle (docs/bundle.js)
```

Python standard library only (tested on 3.10). No install step. To run the demo locally: `cd docs && python3 -m http.server`, then open http://localhost:8000.

### As an MCP server

```bash
python3 -m procurement_agents.mcp_server   # JSON-RPC 2.0 over stdio
```

Tools: `level_bids`, `check_submittal`, `assess_delivery_risk`, `forecast_lead_time`, `check_vendors`, `find_products`, `run_project`, `run_workflow`, `gate_check`. Each takes file contents (`*_text`) or a path. See `mcp.example.json`.

## What it finds on the sample project

- **Bids:** only FICT-C covers the full scope. FICT-B is cheapest at $378,500 but covers 5 of 10 items. FICT-A leaves out supervision, spares and training. FICT-C needs 50% advance and drawings within 10 days.
- **Submittal (Cobalt, Rev A):** three hard deviations (aluminum bus vs copper, ground fault on main only, metering class 1.0 vs 0.5).
- **Pre-qualification:** FICT-A fails the insurance minimum, FICT-B fails five criteria and does not state a sixth, FICT-C passes everything it states but gives no audited financials.
- **Product match:** one catalog product meets all six parameters (CS-3200, from the same vendor as the recommended bid). The others fail short-circuit rating, or current and bus material.
- **Lead time:** transformers quoted at 46 weeks come out at 43.6 to 66.8 weeks (median 56). That history file is invented (see `data/DATA.md`).
- **Debate and gate:** bid leveling proposes FICT-C, spec compliance objects, the gate returns **HOLD** (rules G1 spec deviation, G3 unstated pre-qualification fact, G5 payment and delivery conditions). The chaser queues seven simulated follow-ups, including a request for a revised priced submittal.

## Tests on unseen inputs

`tests/unseen/` holds a different package (panelboards) with different wording and numbers; the tests check that real deviations are found and equal-or-better values are not flagged. `tests/test_workflow.py` covers pre-qualification, catalog matching, the gate rules, the debate, the simulated-only chaser, the audit chain and the advisor override.

## Input formats

- Bid: header `BID <id>: <vendor>`, `Total price (USD): n`, `Quoted lead time: n weeks`, sections `SCOPE INCLUDED`, `EXCLUSIONS`, `COMMERCIAL CONDITIONS`, scope lines `- ID: text`.
- Spec clauses `x.y.z`; submittal items `1.`, `2.`.
- Vendor: header `VENDOR <id>: <name>` then `Label: value` lines. Criteria CSV: `criterion,op,value` (op is `>=`, `<=`, `=` or `yes`).
- Catalog: blocks starting `PRODUCT <id>: <title>` with `Label: value` lines. Requirements CSV: `parameter,op,value`.
- See `data/` and `shared/schema.json`.

## Market and business context

Sourced notes on who buys this, market size, how teams work today, competitors, why now and a pricing idea (labelled unvalidated) are in [docs/MARKET.md](docs/MARKET.md). Every number has a source link.

## Limits

- Parsing expects the formats above. Free-form PDFs need text extraction first.
- Spec checks cover bus material, short-circuit rating, ground fault, metering class, enclosure, seismic, witness test and breaker rating. Other clauses are "not addressed" or "could not compare".
- Delivery risk uses calendar weeks from PO order date. It does not model vendor slippage.
- Vendor and catalog facts are whatever the documents say; nothing is verified outside them.
- The actions are simulated (see above). This is a decision-support and workflow demo, not a payment system.

## Licence

MIT, copyright 2026 Gaurav Jain. See `LICENSE`.
