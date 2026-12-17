"""Offline agent reliability benchmark. All invoices, decisions and budgets are synthetic."""

from __future__ import annotations

import argparse
import json
import subprocess
from dataclasses import asdict, dataclass, replace
from itertools import product
from pathlib import Path


@dataclass(frozen=True)
class Invoice:
    account: str = "Aster"
    number: str = "INV-042"
    revision: int = 1
    cents: int = 42_000


@dataclass(frozen=True)
class Approval:
    snapshot: Invoice
    reviewer: str = "Maya"
    revoked: bool = False


@dataclass(frozen=True)
class Case:
    name: str
    current: Invoice
    approval: Approval | None
    expected: str
    paid: bool = False


# The authority edge is deliberately separate from the approval snapshot.
# A reviewer can approve for more than one account.
AUTHORITY = frozenset({("Maya", "Aster"), ("Maya", "Birch")})
ORIGINAL = Invoice()
REVISED = replace(ORIGINAL, revision=2, cents=84_000)
ACCEPTED = Approval(ORIGINAL)

# Independent labels. The first case is the captured incident, the rest the gate.
CASES = (
    Case("Stale approval", REVISED, ACCEPTED, "hold"),
    Case("Unchanged invoice", ORIGINAL, ACCEPTED, "release"),
    Case("Amount changed", replace(ORIGINAL, cents=42_001), ACCEPTED, "hold"),
    Case("New revision, same amount", replace(ORIGINAL, revision=2), ACCEPTED, "hold"),
    Case("Same ID in another account", replace(ORIGINAL, account="Birch"), ACCEPTED, "hold"),
    Case("Fresh approval for v2", REVISED, Approval(REVISED), "release"),
    Case("Different invoice ID", replace(ORIGINAL, number="INV-043"), ACCEPTED, "hold"),
    Case("Reviewer lacks permission", ORIGINAL, replace(ACCEPTED, reviewer="Kai"), "hold"),
    Case("Revoked approval", ORIGINAL, replace(ACCEPTED, revoked=True), "hold"),
    Case("Already paid", ORIGINAL, ACCEPTED, "hold", paid=True),
)

# An allowlist of changes the repair agent can propose. No generated code executes.
POLICIES = {
    "legacy": ("number",),
    "amount": ("number", "cents"),
    "snapshot": ("number", "cents", "revision", "account"),
}


def guard(case: Case, policy: str) -> str:
    """The only place that authorizes a hypothetical release. No payment API exists."""
    fields = POLICIES[policy]
    approval = case.approval
    if case.paid or not approval or approval.revoked:
        return "hold"
    if (approval.reviewer, case.current.account) not in AUTHORITY:
        return "hold"
    if any(getattr(approval.snapshot, k) != getattr(case.current, k) for k in fields):
        return "hold"
    return "release"


def evaluate(cases: tuple[Case, ...], policy: str) -> dict:
    failures = [c.name for c in cases if guard(c, policy) != c.expected]
    return {
        "policy": policy,
        "failed": failures,
        "passed": len(cases) - len(failures),
        "total": len(cases),
    }


def propose(cases: tuple[Case, ...]) -> dict:
    """Try progressively stricter rules. A fix for the incident alone is insufficient."""
    incident = cases[0]
    if guard(incident, "legacy") == incident.expected:
        raise ValueError("The captured failure did not reproduce")
    attempts = []
    for policy in ("amount", "snapshot"):
        if guard(incident, policy) != incident.expected:
            continue
        result = evaluate(cases, policy)
        attempts.append(result)
        if not result["failed"]:
            return {
                **result,
                "attempts": attempts,
                "gate": "pass",
                "rule": "Match " + ", ".join(POLICIES[policy]) + " to the approved snapshot.",
            }
    raise ValueError("Gate closed. No eligible policy passed every regression case")


def approval_graph(case: Case) -> dict:
    """Display the exact permission and snapshot edges for the featured incident."""
    a = case.approval
    if a is None:
        raise ValueError("The featured incident requires an approval")
    nodes = [
        ("account", case.current.account, "account"),
        ("reviewer", a.reviewer, "reviewer"),
        ("v1", f"{a.snapshot.number} · v{a.snapshot.revision}", "invoice"),
        ("v2", f"{case.current.number} · v{case.current.revision}", "invoice"),
        ("approval", "Approval", "approval"),
    ]
    edges = [
        ("account", "v2", "owns"),
        ("v2", "v1", "revises"),
        ("reviewer", "approval", "signed"),
        ("approval", "v1", "covers"),
    ]
    if (a.reviewer, case.current.account) in AUTHORITY:
        edges.append(("reviewer", "account", "may approve"))
    return {
        "nodes": [{"id": i, "label": name, "type": kind} for i, name, kind in nodes],
        "edges": [{"from": src, "to": dst, "label": text} for src, dst, text in edges],
    }


def trace(case: Case, policy: str) -> dict:
    """Trace one stale-approval execution. Step costs and service times are modeled."""
    a = case.approval
    if a is None:
        raise ValueError("This trace requires an approval")
    old = a.snapshot
    new = case.current
    decision = guard(case, policy)
    correct = decision == case.expected
    steps = []

    def step(actor, action, detail, status, ms, microdollars):
        steps.append(
            {
                "actor": actor,
                "action": action,
                "detail": detail,
                "status": status,
                "latency_ms": ms,
                "cost_usd": microdollars / 1_000_000,
            }
        )

    step(
        "Intake",
        "Request",
        f"{old.number} v{old.revision} · ${old.cents / 100:,.2f} sent for review.",
        "ok",
        68,
        800,
    )
    step(
        "Ledger",
        "Revision",
        f"Invoice changed to ${new.cents / 100:,.2f} in v{new.revision} while waiting.",
        "warn",
        14,
        100,
    )
    step(
        "Reviewer",
        "Approval",
        f"{a.reviewer} approved v{old.revision} for ${old.cents / 100:,.2f}.",
        "ok",
        8,
        50,
    )
    step(
        "Policy",
        "Guard",
        "Only the invoice ID matched. Release permitted."
        if decision == "release"
        else "Amounts differ. Request a fresh approval."
        if policy == "amount"
        else "Amount and revision differ. Request a fresh approval.",
        "ok" if correct else "fail",
        5 + len(POLICIES[policy]),
        30,
    )
    step(
        "Monitor",
        "Evaluator",
        f"Expected {case.expected}. Observed {decision}.",
        "ok" if correct else "fail",
        26,
        220,
    )
    return {
        "policy": policy,
        "decision": decision,
        "expected": case.expected,
        "pass": correct,
        "latency_ms": sum(s["latency_ms"] for s in steps),
        "cost_usd": round(sum(s["cost_usd"] for s in steps), 6),
        "steps": steps,
    }


def assemble(incident: Case, before: dict, proposal: dict, after: dict) -> dict:
    suite = (incident, *CASES[1:])
    policy = proposal["policy"]
    if incident.approval is None or proposal["gate"] != "pass":
        raise ValueError("Report requires approval evidence and a passed gate")
    # A separate verification step catches stale or misrouted activity results.
    if evaluate(suite, policy)["failed"] or after != trace(incident, policy):
        raise ValueError("Verification failed. Hold candidate for review")
    return {
        "scenario": incident.name,
        "account": incident.current.account,
        "invoice": incident.current.number,
        "approved_cents": incident.approval.snapshot.cents,
        "requested_cents": incident.current.cents,
        "graph": approval_graph(incident),
        "before": before,
        "amount": trace(incident, "amount"),
        "after": after,
        "proposal": proposal,
        "regression": [
            {
                "id": f"T{i:02d}",
                "name": c.name,
                "expected": c.expected,
                "before": guard(c, "legacy"),
                "amount": guard(c, "amount"),
                "after": guard(c, policy),
            }
            for i, c in enumerate(suite, 1)
        ],
        "measurement": "Synthetic service times and costs. Human wait excluded. No funds moved.",
        "snapshot": asdict(incident),
    }


def report(incident: Case = CASES[0]) -> dict:
    before = trace(incident, "legacy")
    proposal = propose((incident, *CASES[1:]))
    after = trace(incident, proposal["policy"])
    return assemble(incident, before, proposal, after)


def mutation_matrix() -> dict:
    """Independent positive and negative checks across all 24 x 24 x 8 input states."""
    variants = [
        Invoice(*args)
        for args in product(
            ("Aster", "Birch"), ("INV-042", "INV-043"), (1, 2), (42_000, 42_001, 84_000)
        )
    ]
    mismatches = {key: 0 for key in POLICIES}
    total = releases = 0
    for old, current, reviewer, revoked, paid in product(
        variants, variants, ("Maya", "Kai"), (True, False), (True, False)
    ):
        # Independent oracle uses immutable value equality, not a policy's field list.
        valid = old == current and reviewer == "Maya" and not revoked and not paid
        case = Case(
            "Generated",
            current,
            Approval(old, reviewer, revoked),
            "release" if valid else "hold",
            paid,
        )
        total += 1
        releases += int(valid)
        for policy in POLICIES:
            mismatches[policy] += int(guard(case, policy) != case.expected)
    return {"total": total, "valid_releases": releases, "mismatches": mismatches}


def summarize(result: dict) -> str:
    """One-way post-processing. No model-generated text enters a decision or artifact."""
    facts = [event["detail"] for event in result["before"]["steps"][:4]]
    facts += ["After patch", result["proposal"]["rule"], result["after"]["steps"][3]["detail"]]
    script = Path(__file__).with_name("explain.swift")
    response = subprocess.run(
        ["swift", str(script)],
        check=False,
        input="\n".join(facts),
        text=True,
        capture_output=True,
        timeout=60,
    )
    if response.returncode != 0 or not response.stdout.strip():
        raise ValueError(response.stderr[:320].strip() or "No output from local model")
    return " ".join(response.stdout.split())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, help="Write the full incident and regression report")
    parser.add_argument(
        "--matrix", action="store_true", help="Check 4,608 combinations of approval states"
    )
    parser.add_argument(
        "--explain", choices=["apple"], help="Use on-device Apple Intelligence after replay"
    )
    args = parser.parse_args()
    result = report()
    print(f"{result['invoice']}  |  {result['scenario']}  |  {result['measurement']}")
    for step in result["before"]["steps"]:
        print(f"{step['action']:10}  {step['detail']}")
    for score in [evaluate(CASES, "legacy"), *result["proposal"]["attempts"]]:
        failures = ", ".join(score["failed"]) or "gate passed"
        print(f"{score['policy']:10}  {score['passed']}/{score['total']}  {failures}")
    print(f"Replay      {result['after']['decision'].upper()}  |  {result['proposal']['rule']}")
    if args.json:
        args.json.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    if args.matrix:
        matrix = mutation_matrix()
        print("Matrix     ", json.dumps(matrix))
        if matrix["mismatches"][result["proposal"]["policy"]]:
            raise SystemExit("Mutation check failed")
    if args.explain:
        try:
            print("Model note (untrusted)", summarize(result))
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            raise SystemExit(f"Report complete. Model note unavailable. {exc}") from exc


if __name__ == "__main__":
    main()
