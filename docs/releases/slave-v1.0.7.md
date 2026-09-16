# slave-v1.0.7

- Include the account snapshot in the `/reconciliation` response so Master
  can verify equity, buying power, account blocks, and maintenance margin
  before automatically resuming new entries after broker activity.
- No strategy logic or strategy parameters added to Slave.
