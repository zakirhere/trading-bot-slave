# Slave v1.0.11

## Read-only underlying prices

- Add `/market/underlying-prices` for latest stock trades through the account-local Slave.
- Use Alpaca's IEX feed and return symbol, price, and source timestamp.
- Keep the endpoint strategy-blind; it exposes market facts only and does not place or modify orders.

## Verification

- `77` Slave tests passing.
- Compatible with Master policy releases that request underlying-price snapshots.
