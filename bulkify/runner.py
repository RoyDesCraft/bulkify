import asyncio
import sys

from . import output
from . import config
from .controls import watch_cancellations
from .progress import Progress
from .storage import save_checkpoint, save_failures
from .worker import process_target


def ask_retry(count):
    while True:
        try:
            answer = input(f"{count} downloads still failed. Retry them? [y/N]: ").strip().casefold()
        except (EOFError, KeyboardInterrupt):
            return False
        if answer in {"y", "yes"}:
            return True
        if answer in {"", "n", "no"}:
            return False
        output.info("Please answer y or n.")


async def run_downloads(session, targets, concurrency, preserved=(), duplicates_removed=0):
    remaining = dict(enumerate(targets, 1))
    preserved = list(preserved)
    save_checkpoint(preserved + list(remaining.values()))
    progress = Progress(targets)
    semaphore = asyncio.Semaphore(concurrency)
    lock = asyncio.Lock()
    stop = asyncio.Event()

    async def refresh():
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), timeout=1)
            except asyncio.TimeoutError:
                progress.update()

    async def run_one(task_id):
        try:
            success = await process_target(session, targets[task_id - 1], semaphore, task_id, progress)
        except asyncio.CancelledError:
            progress.cancel_task(task_id)
            return None
        if success:
            async with lock:
                remaining.pop(task_id, None)
                save_checkpoint(preserved + list(remaining.values()))
        return success

    async def run_batch(task_ids):
        workers = {task_id: asyncio.create_task(run_one(task_id)) for task_id in task_ids}
        control = asyncio.create_task(watch_cancellations(workers, progress))
        try:
            return dict(zip(workers, await asyncio.gather(*workers.values())))
        finally:
            control.cancel()
            try:
                await control
            except asyncio.CancelledError:
                pass

    refresher = asyncio.create_task(refresh())
    try:
        results = await run_batch(range(1, len(targets) + 1))
        automatic_retry = True
        while True:
            failed = [task_id for task_id, success in results.items() if success is False]
            if not failed:
                break
            if automatic_retry:
                automatic_retry = False
                output.info(f"\n[RETRY] Automatically retrying {len(failed)} failed tasks")
            elif sys.stdin.isatty():
                progress.close()
                if not ask_retry(len(failed)):
                    break
                output.info(f"[RETRY] Retrying {len(failed)} failed tasks")
            else:
                break
            progress.rendered = False
            progress.update(force=True)
            results.update(await run_batch(failed))
    finally:
        stop.set()
        await refresher
        progress.close()

    ordered = [results[task_id] for task_id in range(1, len(targets) + 1)]
    save_failures(targets, ordered)
    failures = [target for target, success in zip(targets, ordered) if success is False]
    output.show("Session summary")
    output.show(f"Downloaded successfully: {max(0, sum(s is True for s in ordered) - progress.already_downloaded)}")
    output.show(f"Already present: {progress.already_downloaded}")
    output.show(f"Failed: {len(failures)}")
    output.show(f"Canceled: {sum(s is None for s in ordered)}")
    output.info(f"Duplicate tasks removed: {duplicates_removed}")
    output.show(f"Failed download list: {config.FAILED_DOWNLOADS.name}")
    for target in failures:
        output.info("Failed:", target)
