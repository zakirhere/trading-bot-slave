# slave-v1.0.3

## Account activity reporting

- Add a signed, read-only `/broker/activities` endpoint for account activity
  records, including option expiration and assignment activity.
- Add pagination for Alpaca account activities and Master-side client access.
- No order submission, risk-cap, or strategy behavior changed.

## Verification

- Run the full Slave test suite.
- Verify the IRA-LIVE endpoint returns signed account activities after service
  restart.
