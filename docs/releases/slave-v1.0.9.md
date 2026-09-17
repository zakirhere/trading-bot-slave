# Slave v1.0.9

## Change

- Increased the `S1-ZAK-IRA` paper account's configured total open-risk cap
  from `$2,000` to `$6,000`.

## Safety

- The hard total open-risk ceiling remains `$10,000`.
- The 70% equity-based cap remains active and can still reduce the effective
  cap below `$6,000`.
- Per-trade, position-slot, liquidity, and other risk gates are unchanged.
- No live account configuration was changed.
