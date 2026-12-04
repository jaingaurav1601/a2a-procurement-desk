# A2A Procurement Desk

Four small specialist agents for construction procurement, plus a conductor. Built for the Kaya AI Grand Challenge, Track 03 Vertical Agents.

Procurement teams lose days on repeated checks. This repo does each one and shows its work:

| Specialist | Question it answers | Input |
|---|---|---|
| `bid_leveling` | Are these bids for the same scope? What is missing, excluded or conditional? | RFQ scope CSV + bid text files |
| `spec_compliance` | Does the submittal meet the spec, clause by clause? | Spec section + submittal |
| `delivery_risk` | Will each PO arrive before it is needed, what slips if not, and what could the buyer do about it? Ranked. | PO list CSV + schedule CSV (+ history) |
| `lead_time_forecast` | How long will each item really take? A range, not a single number. | Quoted-vs-actual history CSV + quoted weeks |

Outputs feed each other: the forecast feeds delivery risk (an item whose quoted date works but whose late-end forecast does not is marked "at risk"), and bid leveling ends in an award recommendation with reasons that the conductor cross-checks against the submittal. The `conductor` runs all four on a project folder, merges the result and lists what a person must review.

## Design rules

- **Sources on every answer.** Each finding lists the document, the line, clause or row, and a short quote.
- **Confidence and hand-off.** Each finding has a confidence between 0 and 1. Below 0.75, or when the check could not decide, `needs_human` is true with a reason. Silent omissions and ambiguous clauses go to a person, not into a guess.
- **Nothing made up.** Bids carry no unit prices, so scope gaps are flagged, not priced. The cheapest bid is labelled as not comparable when it covers less scope.
- **No invented vendors, products or models.** All sample data is synthetic and marked "(fictional)". See `data/DATA.md`.

## Models, cost and latency

The specialists are **rules-based. They call no LLM.** Model field in every result: `rules-v0.1 (deterministic, no LLM)`.

Measured on the sample project (3 bids, 1 spec, 1 submittal, 4 POs, 10 tasks), Python 3.10, one run of all four specialists plus conductor: **1.7 ms average over 50 runs** (four specialists plus conductor). Cost per run: **$0.00** (no API calls, no network). Each result reports `run_cost_usd` and `latency_s`.

## Run it

```bash
python3 -m procurement_agents.conductor data          # readable report
python3 -m procurement_agents.conductor data --json   # full JSON
python3 -m unittest discover -s tests -v              # 16 tests
```

Python standard library only (tested on 3.10). No install step.

### As an MCP server

```bash
python3 -m procurement_agents.mcp_server   # JSON-RPC 2.0 over stdio
```

Tools: `level_bids`, `check_submittal`, `assess_delivery_risk`, `forecast_lead_time`, `run_project`. Each takes file contents (`*_text`) or a path (`*_path`). See `mcp.example.json` for client config.

## What it finds on the sample project

- **Bids:** only FICT-C covers the full scope. FICT-B is cheapest at $378,500 but covers 5 of 10 items and has a copper-index price clause. FICT-A leaves out supervision, spares and training. FICT-C needs 50% advance and drawings within 10 days.
- **Submittal (Cobalt, Rev A):** three hard deviations (aluminum bus vs copper, ground fault on main only, metering class 1.0 vs 0.5), and three items sent to a person (voltage not stated, rear access added, witness test limited to one attendee).
- **Award:** the bid leveler recommends FICT-C with reasons (full scope, 20.2% above the cheapest quote that covers half the scope, advance payment to negotiate) and marks it for a person to confirm.
- **Lead time:** transformers quoted at 46 weeks come out at a 43.6 to 66.8 week range (median 56) on the sample history. That history file is invented (see `data/DATA.md`); replace it with real purchase history.
- **Delivery:** transformers arrive about 153 days after the need date and generators about 76 days after. The schedule shows both earlier than the PO lead times allow.
- **Conductor:** the one fully scoped bid has a submittal that does not meet spec, so its price needs a revised submittal before award.

## Tests on unseen inputs

`tests/unseen/` holds a different package (panelboards) with different wording, scope IDs and numbers. The tests check that real deviations are found and that equal-or-better values (higher kA, better meter class) are not flagged.

## Input formats

Bid text: header `BID <id>: <vendor>`, `Total price (USD): n`, `Quoted lead time: n weeks`, sections `SCOPE INCLUDED`, `EXCLUSIONS`, `COMMERCIAL CONDITIONS`, scope lines as `- ID: text`. Spec clauses are numbered `x.y.z`; submittal items are `1.`, `2.`. See `data/` and `shared/schema.json` for the result format.

## Limits

- Parsing expects the formats above. Free-form PDFs need text extraction first.
- Spec checks cover bus material, short-circuit rating, ground fault, metering class, enclosure, seismic, witness test and breaker rating. Other clauses are reported as "not addressed" or "could not compare" and go to a person.
- Delivery risk uses calendar weeks from PO order date. It does not model vendor slippage.
- This supports a human buyer. It does not approve submittals or award bids.

## Licence

MIT. See `LICENSE`.
