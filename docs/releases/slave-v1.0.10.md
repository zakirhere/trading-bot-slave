# Slave v1.0.10

## Change

- Enforce total open risk as a percentage of the account's current equity.
- Default and hard maximum are 70%; `TRADEBOT_MAX_OPEN_RISK_EQUITY_PCT` may
  only tighten the limit.
- Remove fixed dollar total-open-risk ceilings, including account-specific
  dollar overrides.

## Safety

- Per-trade risk and position-slot hard guardrails remain active.
- The Slave still fails closed when account equity is missing or non-positive.
- No live trading or deployment was performed.

## Compatibility

- Compatible with Master `policy-v2.2.49` and later.
