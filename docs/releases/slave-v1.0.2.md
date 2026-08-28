# slave-v1.0.2

## IRA-Live capacity alignment

- Align the S1-ZAK-IRA-LIVE deployment's configured concurrent-position cap
  with the Master account policy: 45 position slots.
- The Slave hard safety ceiling remains 100; this is an account-specific
  configuration change, not a relaxation of the hard guardrail.
- No strategy logic or strategy-specific checks were added to Slave.

## Verification

- Run the full Slave test suite.
- Verify the loaded IRA-Live service reports `MAX_CONCURRENT_POSITIONS=45`.
