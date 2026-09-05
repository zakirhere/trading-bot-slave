# slave-v1.0.5

## Broker option activity monitor

- Poll recent Alpaca option activities every 60 seconds from the account-local
  Slave process.
- Persist unseen assignment, exercise, expiration, and option-trade activities
  in the Slave database so restarts do not lose events.
- Expose persisted events through the read-only `/broker/activity-events`
  endpoint for Master consumption.
- No strategy logic, order behavior, or risk caps changed.

## Verification

- Full Slave test suite: 74 passed.
