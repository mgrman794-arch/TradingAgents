# Unified cycle contract

This branch preserves the existing signal and research pipeline and defines the execution contract for the next code change.

## Required behavior

- One asset run creates one cycle; timeframes are inputs to that cycle, not independent model runs.
- The default timeframe bundle is `15m,30m,60m` because these are the canonical frames currently supported by `run_signal.py`.
- All configured engines remain eligible in both plans. Plan selection controls model quality, fallback order, and call budget; it must not silently reduce VIP to one engine.
- A model failure is a failed engine result, not a successful timeframe.
- A signal is published only after the cycle has an explicit result for every requested timeframe and engine.
- The estimate must be calculated from the selected engine/model call plan. The observed total is reported separately when gateway request IDs and usage data are available.

## Safety invariants

- No order placement is added.
- Existing asset groups, market-session gates, ntfy notifications, price guard, and risk rules remain intact.
- No existing engine is deleted.
- No guessed model is treated as verified: repository variables or a successful engine probe must establish a model.
- The implementation must expose `cycle_id`, requested/processed timeframes, engine attempts, successful calls, failed calls, estimated cost, observed cost, and budget decision.

## Acceptance tests

1. A single asset invocation spawns one signal cycle, not one subprocess per timeframe.
2. The cycle payload contains all requested timeframes together.
3. NORMAL and VIP both retain all configured engines until the explicit budget planner decides otherwise, with the decision shown in the report.
4. A 404/unsupported model is recorded as failure and cannot produce a green pass.
5. The estimate is non-zero only for planned calls and the observed amount is never presented as estimated.
6. Existing engine-test, list-models, ntfy-test, session-gate, and price-guard paths remain available.
