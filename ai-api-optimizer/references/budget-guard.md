# Reserve cost before dispatch

`scripts/budget_guard.py` provides a Python standard-library SQLite ledger for
one evaluation run. It makes no API calls. Adapters must actually use it before
each billable dispatch; installing the skill or estimating a budget does not
activate enforcement.

## Commands

```bash
python <skill-dir>/scripts/budget_guard.py init <run-dir>/budget.sqlite --cap-usd 5
python <skill-dir>/scripts/budget_guard.py reserve <run-dir>/budget.sqlite --id candidate-001 --bound-usd 0.02
python <skill-dir>/scripts/budget_guard.py settle <run-dir>/budget.sqlite --id candidate-001 --actual-usd 0.013
python <skill-dir>/scripts/budget_guard.py status <run-dir>/budget.sqlite
```

Use the already authorized run cap; the example values do not authorize spend.
`init` fixes the cap. Repeating it can verify the same cap but cannot increase or
replace it. `reserve` and `settle` never initialize a missing ledger.

`reserve` uses `BEGIN IMMEDIATE` so concurrent processes share one atomic
decision. New reservations fit only when outstanding full bounds plus settled
actual costs plus the new bound do not exceed the cap. Every dispatch requires a
new unique ID, including retries. A successful old ID must never be reused to
authorize another call. Status is informative; only a newly successful reserve
authorizes that dispatch.

`settle` replaces one outstanding bound with a known actual charge. A timeout,
crash, disconnect or missing usage field is not evidence that the charge was
zero. Leave its reservation outstanding until authoritative billing is known.
There is deliberately no automatic release, expiry, cancellation or cap-reset
command. Already settled IDs cannot be overwritten.

If an actual charge exceeds its reserved bound, settlement **persists the
charge**, reports the overrun and permanently blocks new reservations in that
ledger. It does not roll back the charge merely because it was unexpectedly
high. Inspect the record and correct the bound/accounting assumptions before a
new authorized experiment. Never create a fresh ledger to evade the existing
run's cap or unresolved reservations.

CLI exit codes: `0` success; `2` invalid input, duplicate ID or ledger error;
`3` reservation denied; `4` settlement saved an overrun. Exit `4` means the charge
was recorded. Inspect `status` rather than retrying that settlement blindly.

## Wire into the provider adapter

Import `BudgetLedger`, `BudgetError` and `BudgetDenied` from `budget_guard.py`
using the skill's scripts directory on the adapter's import path. The public API:

```python
ledger = BudgetLedger.initialize(path, cap_usd="5")  # setup once
ledger = BudgetLedger(path)                         # use an existing ledger
ledger.reserve("unique-request-id", bound_usd="0.02")
ledger.settle("unique-request-id", actual_usd="0.013")
report = ledger.status()
```

An adapter's flow should look like this. The provider function and cost
extraction are project-specific, not supplied by this helper:

```python
from uuid import uuid4
from budget_guard import BudgetLedger

ledger = BudgetLedger(run_budget_path)
call_id = uuid4().hex
ledger.reserve(call_id, bound_usd=conservative_maximum_usd)
# A ledger error or denial aborts dispatch. No finally-block releases money.
response = call_provider_with_bounded_tokens_and_tools(request)
actual = authoritative_cost_as_decimal_string_or_none(response)
if actual is not None:
    report = ledger.settle(call_id, actual_usd=actual)
    if report["dispatch_blocked"]:
        raise RuntimeError("Budget overrun recorded; stop further dispatch.")
# On errors or unknown charges, the reservation remains in the persistent file.
```

Amounts are USD only, expressed as decimal strings, integers or `Decimal`
values. Floats, booleans, negative values, NaN and infinity are rejected. Parse
provider JSON monetary numbers with `parse_float=Decimal` when possible. The
ledger uses integer nanoUSD, rounds bounds/charges upward, and rounds the
authorized cap downward so rounding cannot increase permission to spend. It
does not depend on floating-point arithmetic or Decimal's ambient precision.
Individual values are limited to signed 64-bit nanoUSD storage.

## Limits of the guarantee

The guard enforces **reservation accounting**, not the provider's final bill.
Each bound must cover the real maximum charge for that dispatch: input, bounded
output/reasoning, tools/search, cache charges and any billed internal work.
Every grader, retry, fallback, agent turn and paid prompt optimizer must use the
same ledger or be included in a verified conservative bound. Disable unguarded
hidden retries or instrument them. Ledger errors must stop dispatch.

It is insufficient to place this script around an unrestricted `promptfoo eval`
or Ori command and claim per-request enforcement. Integrate it into the actual
provider/judge callbacks, or report that backend's spending controls as separate
and unverified. If a valid maximum charge cannot be bounded, do not claim a hard
run cap from this helper. Use the user's approved alternative or stop that paid
path after completing free preparation.

Use a local filesystem with reliable SQLite locking, one ledger per authorized
run, and preserve the ledger across restarts. Multiple hosts need a shared
transactional budget service; copying the SQLite file to each worker creates
independent budgets. Existing in-flight work may still complete after an
overrun is discovered. Combine bounded adapters with provider-side limits where
available and report the remaining exposure honestly.
