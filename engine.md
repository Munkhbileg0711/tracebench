# How Tracebench checks an approval

Maya reviews a $420 invoice. While her decision is pending, the invoice changes to $840. Her approval still refers to the original revision. Both versions have the same invoice number and Maya still has permission to approve for the account. Should a tool proceed?

## Replay it offline

Run these in this directory with Python 3.10 or newer. The default path uses the standard library and synthetic data.

```sh
python3 tracebench.py --matrix
python3 -m unittest -v
```

The [policy code](tracebench.py) stores the invoice and its approved snapshot as immutable values. It checks the reviewer’s authority separately from the approval’s scope. For example, Maya can approve invoices in two accounts. Her approval in one account cannot authorize a transaction in the other.

A deterministic repair routine tries two reviewed rules. It first reproduces the incident, then scores each viable change against ten labeled cases. The first change fixes this particular incident but leaves two other failures. The second passes all ten cases. The verifier checks the chosen policy and the replay independently before producing the report.

| Scope checked against the approval | Labeled cases passed | Generated mismatches |
| --- | ---: | ---: |
| Invoice number | 6 / 10 | 264 |
| Number and amount | 8 / 10 | 72 |
| Account, number, revision and amount | 10 / 10 | 0 |

The extra matrix compares 24 approved snapshots against 24 current invoices, two reviewers, two revocation states and two payment states. An independent oracle checks immutable value equality and eligibility. Of 4,608 combinations, 24 should release, including freshly approved revisions. A rule that always holds fails those cases. This finite check says nothing about inputs outside the chosen domains.

## Test recovery with Temporal

Install the [Temporal CLI](https://temporal.io/setup/install-temporal-cli) and make sure the `temporal` executable is on your path. The runner starts an ephemeral development server on loopback. The Python SDK is optional for the offline benchmark.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-temporal.txt
.venv/bin/python run_temporal.py
```

1. [Worker A](run_temporal.py) starts an [approval workflow](durable.py). A workflow update commits revision 2. Worker A stops.
2. The driver sends the approval of revision 1 while no worker is polling. This simulates a delayed human response.
3. Worker B recovers state and executes three activities to observe the failure, test candidate rules and verify the chosen rule.
4. The driver checks the full result against the offline reference, stops Worker B and replays Temporal’s event history to check workflow determinism. Scheduling can change the number of recorded events.

This tests worker replacement with a live server. The server uses memory and exits after the run. The demo never attempts a payment or deploys a policy to an external service.

## Optional on-device explanation

```sh
python3 tracebench.py --explain apple
```

On a compatible Mac with Swift, Apple Intelligence and the [Foundation Models framework](https://developer.apple.com/documentation/foundationmodels), this sends a few synthetic event descriptions to [a local model](explain.swift). Its annotation appears after the checks complete. The model cannot select a policy, release an invoice, edit the report or run tools. An unavailable model leaves the deterministic result intact.

## Regenerate the exhibit

```sh
python3 tracebench.py --json trace.json
python3 refresh_view.py
python3 -m unittest -v
```

The [recorded fixture](trace.json) contains the graph, approval snapshot, step details, candidate failures and expected outcomes. The latency and cost fields are illustrative inputs, excluding the human wait and optional model call.
