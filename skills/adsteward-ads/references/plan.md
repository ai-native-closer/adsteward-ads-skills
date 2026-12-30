# From business goal to a launch test

## Establish unit economics

Ask for the acquisition unit, market, customer type, margin window and a maximum test loss. Work with first-order economics unless the buyer has retention data for comparable cohorts. Use revenue net of discounts and returns. Subtract product, fulfillment, payment, servicing and other variable costs once.

- Allowable acquisition cost = contribution before ads minus required contribution after ads.
- Revenue ROAS floor = revenue on the same basis as the ad report / allowable cost.
- Click price ceiling for a scenario = allowable cost × assumed purchase rate per click.
- For qualified pipelines work back from a win via [lead quality](leads.md).

Illustration. A $100 net order with $55 variable cost and a $15 contribution requirement leaves $30 for acquisition. At a 2% click-to-order rate that implies a $0.60 CPC ceiling and 3.33× revenue ROAS. At 1%, the ceiling is $0.30. If the reported value includes tax or gross sales, reconcile that numerator before setting any target. If allowable cost is zero or negative, fix the economics first.

A $600 test at $30 per order buys about 20 expected orders at target. Across four equal ad sets that is about five each. This is a planning scenario with limited power. Consolidate delivery or extend the test before adding segments.

## Select the first hypothesis

| Evidence | First design | Evidence that would change the choice |
|---|---|---|
| Specific high-intent searches, viable CPC, matching product page | Google Search. Separate brand and acquisition reporting. Group by buyer intent and landing page. | High informational share or CPC above affordable range. Compare buyer-supplied intent totals and page conversion. |
| Clean catalog, available variants and reliable purchase values | Shopping or Performance Max. Group only where margin, stock or geography changes the decision. | Feed disapprovals, bad item IDs, mismatched value or limited stock. Resolve those first. |
| Product needs demonstration, viable audience and usable creative | Meta sales or leads objective matched to the measurable outcome. Start with a control and one challenger. | Weak post-click intent, unqualified leads or a broken purchase signal. Trace the funnel. |

Pick one campaign boundary for each real constraint such as region, goal or independent budget. Map offer → audience or intent → ad promise → matching headline → evidence → one next action. Check mobile load, price, stock, forms and confirmation in that order. Separate customers from prospects where acquisition economics differ.

## Propose a reversible experiment

For an eligible recommendation from this skill, [save a plan and review actual results](experiment.md) before proposing another change. Keep the success criterion, spend limit and check date available for the next review.

Write a brief the operator can execute. Specify start conditions, eligible traffic, control, variant, split, success metric, minimum business improvement, quality guardrail, loss limit and review date. Use platform randomized experiments where available. A sequential before/after comparison remains sensitive to seasonality and auction changes.

Example for an outdoor product. Keep the same offer, audience, landing page and product demonstration. Show the packed size in the first shot of the challenger and the setup step in the control. Use mature first-order CPA as the outcome and net contribution as a guardrail. If engagement rises while contribution falls, retain the control.

Before a launch, verify [measurement](measurement.md), run a test conversion through the buyer's normal QA process and record existing settings. Stop early for broken measurement, stock loss or the agreed spend limit. At the planned readout compare mature outcomes and uncertainty. If evidence is thin, report an inconclusive result and the cost of another window. Carry winners to [budget review](budget.md) only after validating repeatability.
