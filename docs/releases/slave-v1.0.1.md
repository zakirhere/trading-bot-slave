# Slave executor v1.0.1

Date: 2026-08-12

## Classification

Trading-safety hotfix. Approved for on-demand deployment outside the normal
Thursday release window to restore fail-closed Live entry scheduling without
bypassing reconciliation.

## Changes

- Reconcile only the requested submitted order during an instruction-status
  lookup.
- Preserve the existing full submitted-order reconciliation path for explicit
  batch reconciliation.
- Eliminate the N-by-N Alpaca order-status request amplification that could
  trigger `429 Too Many Requests`, make EOD reconciliation return 502, and
  leave the affected Master account paused the following session.

## Safety and compatibility

- No strategy logic or parameters were added to Slave.
- No risk limit, live-trading gate, reconciliation requirement, or halt
  behavior changed.
- Compatible with Master policy v1.7.0.

## Verification

- `25 passed` in focused executor/server tests.
- `72 passed` in the complete Slave test suite.
- `git diff --check` clean.
