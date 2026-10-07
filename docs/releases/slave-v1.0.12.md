# slave-v1.0.12 — confirmed close-instruction cancellation

- Add authenticated `POST /instructions/<instruction_id>/cancel` with `confirm=true`.
- Restrict cancellation to a locally recorded, submitted option-spread close whose broker client-order ID matches that instruction. Unknown instructions, opening orders and mismatched broker identity cannot be canceled by this endpoint.
- Cancel a single order through Alpaca `DELETE /v2/orders/<order_id>`, then fetch its actual status. A successful cancellation request is not proof of cancellation. Re-read on a 422 fill/cancel race; never assume the position is gone.
- Preserve canceled partial-fill details and reconcile full fills. Repeated requests do not issue another cancellation for terminal or pending-cancel orders. Invalid terminal fill quantities fail closed.
- Advertise `close_instruction_cancellation` through health capabilities. No strategy parameters or decision logic are moved onto Slave.

Compatible with Master **policy-v2.8.10**. Deploy this executor version first on all three local Slaves and the remote VPS Slave, keeping per-account configuration and live/paper mode unchanged. Retain prior immutable releases for rollback.

Full Slave suite: **85 tests passed**. Verification includes the HTTP route, explicit confirmation, instruction ownership, pending cancellation, terminal replay, partial fills, 422 fill races and the single-order broker API call. Local release tag: `slave-v1.0.12`. Publication/deployment remain pending; this session cannot verify running live/VPS endpoints or write the operational service/release directories outside its writable roots.
