"""Temporal orchestration. Only activities access the policy library."""

from datetime import timedelta

from temporalio import activity, workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from tracebench import CASES, Approval, Case, Invoice, assemble, propose, trace


@activity.defn
async def observe(incident: Case) -> dict:
    return trace(incident, "legacy")


@activity.defn
async def repair(incident: Case) -> dict:
    return propose((incident, *CASES[1:]))


@activity.defn
async def verify(incident: Case, before: dict, candidate: dict) -> dict:
    replay = trace(incident, candidate["policy"])
    if not replay["pass"]:
        raise ValueError("Replay failed. Candidate held back.")
    return assemble(incident, before, candidate, replay)


@workflow.defn
class ApprovalRun:
    """Bounded single-incident simulation, with revision updates and an approval signal."""

    @workflow.init
    def __init__(self, original: Invoice) -> None:
        self.approval: Approval | None = None
        self.current = original

    @workflow.update
    def revise(self, new: Invoice) -> int:
        current = self.current
        if (
            self.approval is None
            and new.revision > current.revision
            and (new.number, new.account) == (current.number, current.account)
        ):
            self.current = new
        return self.current.revision

    @workflow.signal
    def approve(self, approval: Approval) -> None:
        if self.approval is None:
            self.approval = approval

    @workflow.run
    async def run(self, original: Invoice) -> dict:
        await workflow.wait_condition(lambda: self.approval is not None, timeout=timedelta(days=2))
        incident = Case("Stale approval", self.current, self.approval, "hold")
        timeout = timedelta(seconds=10)
        retries = RetryPolicy(maximum_attempts=2, non_retryable_error_types=["ValueError"])
        before = await workflow.execute_activity(
            observe, incident, start_to_close_timeout=timeout, retry_policy=retries
        )
        candidate = await workflow.execute_activity(
            repair, incident, start_to_close_timeout=timeout, retry_policy=retries
        )
        return await workflow.execute_activity(
            verify,
            args=[incident, before, candidate],
            start_to_close_timeout=timeout,
            retry_policy=retries,
        )
