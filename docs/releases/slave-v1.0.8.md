# slave-v1.0.8

- Add a guarded account-local endpoint for Alpaca long-option exercise.
- Validate explicit confirmation, market-open status, held long-put position,
  and sufficient underlying shares before calling Alpaca's exercise API.
- Keep the feature disabled by default with
  `TRADEBOT_AUTO_EXERCISE_PROTECTIVE_PUTS=0`.
- No strategy logic or strategy parameters added to Slave.
