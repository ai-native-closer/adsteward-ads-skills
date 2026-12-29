# Measurement triage

Establish which decision is blocked. Pick a transaction, qualified lead or other agreed business outcome. Find the earliest divergence using aggregate counts or a redacted trace supplied by the owner. Keep order IDs, personal data, secrets and raw customer payloads outside the conversation.

## Reconcile in order

1. **Definition.** Match the event, status, currency, taxes, refunds, geography, customer type and account timezone. Compare unique orders with unique orders. Separate submitted forms, qualified leads and wins.
2. **Clock.** Check event date versus ad interaction date, attribution window, click and view credit, import delay and late returns. Compare the same complete period after the slowest material delay. If the export is June 5 with a seven-day delay, May 28 is the last eligible date.
3. **Collection.** Follow checkout or form success through browser, server, analytics and the business system. Look at one successful test, one refresh or retry, and a canceled action. Ask for aggregate pass or fail results only.
4. **Attribution.** Isolate channel credit, modeled outcomes and consent effects after collection reconciles. A store can count a direct return while an ad system credits the earlier click.
5. **Spend.** Match account totals, tax, adjustments and time range. Exclude duplicate totals introduced by conversion-action breakdowns. Verify that missing campaign rows did not change the comparison.

## Platform checks

- **Google Ads.** Inspect campaign goal overrides, primary and secondary actions, counting method and value source. Check for native tracking and a GA4 import covering the same order. Compare Conversions with All conversions for the selected action. Inspect conversion-time reporting when reconciling a shop. A checkout-domain change warrants checking transaction IDs, cross-domain sessions, consent and click identifier preservation.
- **Meta.** Confirm the data source and optimization event. For a browser Pixel and Conversions API pair, check the matching event name and event_id for the same action, reuse on retries and uniqueness across different transactions. Verify value, currency, timestamps, test-event status and deduplication diagnostics. Compare click-only and view-inclusive reporting on the same basis.
- **CRM.** Compare lead creation cohort, stage timestamps, duplicate handling and import acceptance. A sales-cycle lag can hide valid wins. Consult [lead quality](leads.md).

## Decide what is usable

Example. The store records 100 paid orders. Collection logs show 100 browser and 80 server events. If those 80 are paired retries of the same actions, 100 unique events may be correct. Check the deduplication diagnostics. A platform claiming 70 attributed purchases is a separate attribution question.

For a step-change, split by browser, device, geography, checkout path and release date until the break is localized. Give the measurement owner one falsifiable check, its expected count and the recheck date. Continue with delivery or cost observations while outcomes are disputed. Withhold `--verified` and budget recommendations until the owner reconciles the event, lag and scope. Rerun both windows after corrections.
