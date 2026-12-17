"""Start an isolated Temporal server, replace the worker, then replay the completed history."""

import asyncio
import shutil
from uuid import uuid4

from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Replayer, Worker

from durable import ApprovalRun, observe, repair, verify
from tracebench import ACCEPTED, ORIGINAL, REVISED, report


async def run() -> None:
    binary = shutil.which("temporal")
    if not binary:
        raise SystemExit("Install Temporal CLI first. This demo does not download binaries.")
    async with await WorkflowEnvironment.start_local(dev_server_existing_path=binary) as env:
        queue = "tracebench-" + uuid4().hex

        def worker() -> Worker:
            return Worker(
                env.client,
                task_queue=queue,
                workflows=[ApprovalRun],
                activities=[observe, repair, verify],
            )

        async with worker():
            handle = await env.client.start_workflow(
                ApprovalRun.run, ORIGINAL, id=queue, task_queue=queue
            )
            revision = await handle.execute_update(ApprovalRun.revise, REVISED)
            if revision != 2:
                raise RuntimeError("Revision was not committed")
            print("Worker A   |  Waiting for approval. Revision 2 committed.", flush=True)

        # This approval reaches the server while *no worker* is polling.
        await handle.signal(ApprovalRun.approve, ACCEPTED)
        print("No worker  |  Server accepted the revision 1 approval.", flush=True)
        async with worker():
            result = await handle.result()
            if result != report():
                raise RuntimeError("Temporal and deterministic reference reports diverged")
            history = await handle.fetch_history()
            print(
                "Worker B   |  Restored state. Report matches the offline simulation.", flush=True
            )

        await Replayer(workflows=[ApprovalRun]).replay_workflow(history)
        print(f"Replay     |  {len(history.events)} Temporal events replayed without divergence.")


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(run(), timeout=60))
