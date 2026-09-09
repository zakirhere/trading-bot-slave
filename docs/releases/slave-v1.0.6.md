# slave-v1.0.6

- Scale the per-trade risk gate by order quantity.
- For a configured `$100` per-contract cap, quantity 2 now permits up to
  `$200` total trade risk.
- Preserve the hard maximum of `$500` per contract and all total-open-risk and
  position-count guardrails.

Verification: Slave risk tests pass.
