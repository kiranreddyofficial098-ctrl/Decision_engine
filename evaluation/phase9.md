# Phase 9 evaluation

**18/18 runs passed**

Local API and LangGraph with a temporary MongoDB copy. Model responses are fixtures.
Times include chat through the first terminal snapshot or approval pause, excluding Admin review.
Matches require the correct product ID and values. Peak counts overlapping tasks.

| Scenario | Passed | Median ms | Matches / expected | Returned | Peak | Edges | Mappings | Simulated calls |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| declining | 3/3 | 55.7 | 72 / 72 | 72 | 1 | 6 | 0 | 3 |
| low_stock | 3/3 | 12.4 | 6 / 6 | 6 | 1 | 6 | 0 | 3 |
| rising_low | 3/3 | 30.8 | 6 / 6 | 6 | 2 | 9 | 0 | 3 |
| top_stock | 3/3 | 36.1 | 15 / 15 | 15 | 1 | 12 | 3 | 3 |
| low_sales | 3/3 | 25.8 | 6 / 6 | 6 | 1 | 12 | 3 | 3 |
| reorder | 3/3 | 37.0 | 3 / 3 | 3 | 4 | 18 | 0 | 3 |

Counts are summed over completed repetitions. Peak is the maximum per run.
An edge is a checked prerequisite. A mapping also checks that the consumer received the selected product IDs.

## Decision checks

Sales trends compare the first and last calendar months in the requested period. Growth requires positive baseline units. The 90-day period starts September 2, so its first month is partial. Low stock includes equality with the reorder threshold.
November reorder quantity is lead-time demand rounded up plus safety stock, minus stock and timely receipts. Overdue deliveries and maximum stock constraints are checked separately.

## Approval and scope

Isolated approvals checked including unauthorized and duplicate attempts: 3.
These scores assess the workflow given the supplied interpretation. They do not measure live Groq accuracy or latency.
