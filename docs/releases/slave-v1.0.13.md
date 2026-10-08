# slave-v1.0.13 — guarded residual short-stock cover

Treat an explicitly marked stock buy as a reducing close only after Slave
independently verifies it exactly flattens an existing short equity position.
Reject absent/long/mismatched positions, invalid quantities, halted state,
and overlapping or incomplete open-order facts. Broker-block and market-open
checks remain active. Normal stock buys retain existing entry risk checks.
Existing instruction/client-order idempotency remains in effect.

Compatible with Master policy-v2.8.10 and policy-v2.8.11. Deploy only the
S1-ZAK-IRA paper executor for this owner-authorized assignment-residue fix.
No live flags, account credentials, option risk caps, or strategy settings
change. Full Slave suite: **92 tests passed**, including exact cover,
over-cover, partial cover, absent/long positions, halt, and conflicting orders.
