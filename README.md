# Tracebench

**What happens when an invoice changes while an agent is waiting for human approval?**

Maya approves a $420 invoice. A worker restarts. By the time the agent resumes, the same invoice number refers to an $840 revision. A successful workflow recovery can still produce the wrong decision.

[Open the interactive replay](https://munkhbileg0711.github.io/tracebench/) · [Watch the 90-second walkthrough](https://munkhbileg0711.github.io/tracebench/walkthrough.mp4) · [Read the implementation notes](engine.md)

[![Tracebench incident viewer with the approval graph, step timings and three policy checks](demo.png)](https://munkhbileg0711.github.io/tracebench/)

## Run it

Open `index.html` in a browser. Select **ID + amount**, expand the cases and see why the first repair fails. Change the invoice account and approve the new revision in the sandbox.

The offline benchmark uses Python 3.10+ and the standard library.

```sh
python3 tracebench.py --matrix
python3 -m unittest -v
```

| Fields bound to the approval | Labeled cases passed | Mismatches in 4,608 combinations |
|---|---:|---:|
| Invoice number | 6 / 10 | 264 |
| Number and amount | 8 / 10 | 72 |
| Account, number, amount and revision | 10 / 10 | 0 |

A guard that blocks every action would miss 24 valid releases. The [matrix](tracebench.py) checks both directions against a separate reference rule. The policy search uses just the ten labeled examples. The larger set checks the result independently over a finite input domain.

## Recover the workflow

![Temporal workflow with a worker handoff and three evaluation activities](architecture.svg)

With the [Temporal CLI](https://temporal.io/setup/install-temporal-cli) on your path, run the optional integration exercise.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-temporal.txt
.venv/bin/python run_temporal.py
```

The first worker accepts an invoice update and stops. The local Temporal server accepts an approval signal while no worker is polling. A second worker restores state, compares the report with the offline run and hands the event history to the SDK replayer.

### Scope and design

- A bounded repair routine tries two predefined rules. A candidate must pass all ten checks before the incident is replayed. There is no code generation or automatic deployment.
- The optional `python3 tracebench.py --explain apple` command uses the on-device model on a compatible Mac to summarize the result. It cannot change a decision. See [setup](engine.md).
- The graph and all records are synthetic. Service times and costs are modeled examples. The demo never moves money. A real deployment would also need a transactional release check, authenticated approvals, durable idempotency keys and a review process for policy changes.

Built by Munduu Munkhburen with Codex assistance.
