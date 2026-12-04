# Sample data (all synthetic)

Everything in /data is invented for this project to test the specialists. There is no real tender, vendor, product or model number.
Vendor names are marked "(fictional)". Prices, lead times and ratings are made up and chosen so each specialist has real work to do:

- Bids A, B, C quote the same package with different scope and exclusions (B omits metering and seismic; A omits supervision, spares and training; C includes all but needs 50% advance and drawings in 10 days).
- The spec and Submittal C differ on purpose: aluminum vs copper bus, ground-fault on main only, class 1.0 vs 0.5 metering, rear access added, witness test limited to 1 attendee.
- The schedule and POs hide risk on purpose: transformer lead time vs need date, and a switchgear window with little float.

How it was built: written by hand. Specs follow the general shape of common low-voltage switchboard requirements; the numbers are not from any real project.

## Lead time history (data/history/lead_time_history.csv)

150 invented records (30 per category: switchgear, transformer, generator, cable, panelboard) made with a seeded random generator (seed 20261204). Quoted weeks are drawn around a typical value per category and actual weeks are quoted weeks times a random ratio with a category-specific mean and spread. They are NOT market data. They exist to test the forecast code. Replace the file with your own purchase history to get real ranges.
