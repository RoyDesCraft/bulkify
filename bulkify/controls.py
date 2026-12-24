import asyncio
import os
import re
import sys

from . import output


async def watch_cancellations(tasks, progress):
    if os.name != "nt" or not sys.stdin.isatty():
        return
    import msvcrt
    output.info("[CONTROL] Type cancel <row number> and press Enter to leave a task queued.")
    buffer = ""
    while any(not task.done() for task in tasks.values()):
        while msvcrt.kbhit():
            char = msvcrt.getwch()
            if char in {"\r", "\n"}:
                command = buffer.strip()
                buffer = ""
                match = re.fullmatch(r"cancel\s+(\d+)", command, re.I)
                if match:
                    task_id = int(match.group(1))
                    worker = tasks.get(task_id)
                    if worker is not None and not worker.done():
                        worker.cancel()
                        sys.stdout.write(f"\n[CONTROL] Canceling task #{task_id}; it will remain queued.\n")
                    else:
                        sys.stdout.write(f"\n[CONTROL] No active task #{task_id}.\n")
                elif command:
                    sys.stdout.write("\n[CONTROL] Use cancel <row number>.\n")
                sys.stdout.flush()
                progress.update(force=True)
            elif char == "\b":
                buffer = buffer[:-1]
            elif char in {"\x00", "\xe0"}:
                if msvcrt.kbhit():
                    msvcrt.getwch()
            else:
                buffer += char
        await asyncio.sleep(0.1)
