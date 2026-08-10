# Slave executor v1.0.0

Release date: 2026-08-09

## Status

Initial immutable Slave executor baseline for the versioned Master/Slave
release model. This release is intended to be tagged as `slave-v1.0.0` after
the full test suite passes.

## Scope

- Strategy-blind resolved-instruction execution.
- Account-local broker credentials, state, database, halt controls, and risk
  gates.
- Instruction replay protection and transport authentication.
- Broker position, order, account, clock, health, instruction-status, and
  reconciliation endpoints used by Master.
- Per-account macOS and Ubuntu service installation support.

## Release rules

- The tag is immutable and must never be moved or reused.
- Compatible v1 fixes are released from `release/slave-v1` as
  `slave-v1.x.y` and forward-ported when applicable.
- Slave releases contain no strategy policy and are versioned independently
  from Master policy releases.

