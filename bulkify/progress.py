import shutil
import sys
import time

from . import output
from .spotify_urls import normalize_url, parse_url, target_url
from .text import album_label, format_clock, track_label, truncate

PHASE_COLORS = {
    "Planned": "90",
    "Starting": "94",
    "Converting": "93",
    "Downloading": "96",
    "Searching metadata": "95",
    "Finalizing": "94",
    "Done": "92",
}
IDLE_PHASES = {"Planned", "Done", "Failed"}


class Progress:
    def __init__(self, targets):
        self.total = len(targets)
        self.tasks = {}
        self.finished_tasks = set()
        self.failed_tasks = set()
        self.started = time.monotonic()
        self.duration_samples = []
        self.last_render = 0.0
        self.rendered = False
        self.rendered_lines = 0
        self.interactive = sys.stdout.isatty() and output.mode != output.FULL
        for task_id, target in enumerate(targets, 1):
            self.tasks[task_id] = self._create_task(task_id, target)
            if self.tasks[task_id]["already_done"]:
                self.finished_tasks.add(task_id)
        self.already_downloaded = self.done = len(self.finished_tasks)

    def _create_task(self, task_id, target):
        link = target_url(target)
        data = target if isinstance(target, dict) else {}
        kind, spotify_id = parse_url(link)
        artist, album = data.get("artist"), data.get("album")
        metadata = data.get("metadata")
        if kind == "track" and isinstance(metadata, dict):
            name = track_label(metadata.get("artist") or artist, metadata.get("title"),
                               metadata.get("album") or album)
        else:
            name = album_label(artist, album)
        done = bool(data.get("already_done"))
        return {
            "id": task_id,
            "type": (kind or "track").title(),
            "name": name or spotify_id or link,
            "url": normalize_url(link),
            "already_done": done,
            "detail": "",
            "stats": "",
            "phase": "Done" if done else "Planned",
            "started": None,
            "finished": None,
            "error": None,
        }

    def update(self, current=None, phase=None, detail=None, force=False, task_id=None, stats=None):
        changed = False
        task = self.tasks.get(task_id)
        if task is not None:
            if current and (task["type"] == "Track" or task["name"] != current):
                task["name"] = current
                if task["type"] == "Track":
                    task["detail"] = ""
                changed = True
            if detail is not None and task["detail"] != detail:
                task["detail"] = detail
                changed = True
            if stats is not None and task["stats"] != stats:
                task["stats"] = stats
                changed = True
            if phase:
                if phase != "Converting":
                    task["stats"] = ""
                if task["phase"] != phase:
                    task["phase"] = phase
                    if phase != "Failed":
                        task["error"] = None
                        self.failed_tasks.discard(task_id)
                    if phase == "Done" and task["finished"] is None:
                        task["finished"] = time.monotonic()
                    changed = True
                if phase != "Planned" and task["started"] is None:
                    task["started"] = time.monotonic()
                    changed = True
        now = time.monotonic()
        if not force and not changed and now - self.last_render < 1:
            return
        if self.interactive:
            self.last_render = now
            self._render(now)
        else:
            self._log(now, None if output.mode == output.MINIMAL else task, changed or force, force)

    def _summary(self, now):
        return (f"{self.done}/{self.total} processed | Failed: {len(self.failed_tasks)} | "
                f"Elapsed: {format_clock(now - self.started)} | ETA: {self.estimate_remaining()}")

    def _log(self, now, task, relevant, force):
        summary = f"[{self._summary(now)}]"
        if task is not None and relevant:
            status = task["error"] or " | ".join(filter(None, (task["phase"], task["stats"])))
            name = task["name"]
            if task["detail"]:
                name += f" | Track: {truncate(task['detail'])}"
            print(f"{summary} {task['type']} | {status} | {name}", flush=True)
            self.last_render = now
        elif force or now - self.last_render >= 10:
            print(summary, flush=True)
            self.last_render = now

    def _render(self, now):
        if output.mode == output.MINIMAL:
            self._render_minimal(now)
            return
        terminal = shutil.get_terminal_size(fallback=(88, 24))
        width = 24
        filled = int(width * min(1.0, self.done / max(1, self.total)))
        bar = f"\033[92m{'#' * filled}\033[90m{'-' * (width - filled)}\033[0m"
        rows = [f"[{bar}] {self._summary(now)}",
                f"\033[90mAlready downloaded: {self.already_downloaded} items\033[0m"]
        pending = [t for t in self.tasks.values() if not t["already_done"]]
        active = [t for t in pending if not t["error"] and t["phase"] not in IDLE_PHASES]
        done = [t for t in pending if t["phase"] == "Done"]
        planned = [t for t in pending if t["phase"] == "Planned"]
        rows.append(f"Planned: {len(planned)} remaining")
        shown = (active + done[-4:] + planned[:8])[:max(1, terminal.lines - 5)]
        hidden = [
            (len(active) - sum(t["phase"] not in IDLE_PHASES for t in shown), "active"),
            (len(planned) - sum(t["phase"] == "Planned" for t in shown), "planned"),
            (len(self.failed_tasks), "failed"),
            (len(done) - sum(t["phase"] == "Done" for t in shown), "done"),
        ]
        total_hidden = sum(count for count, _ in hidden)
        if total_hidden > 0:
            parts = ", ".join(f"{count} {label}" for count, label in hidden if count)
            rows.append(f"Hidden: {total_hidden} ({parts})")
        rows.extend(self._row(task, now, terminal.columns) for task in shown)
        if self.rendered:
            sys.stdout.write(f"\033[{max(1, self.rendered_lines - 1)}A\r\033[J")
        sys.stdout.write("\n".join(rows))
        sys.stdout.flush()
        self.rendered = True
        self.rendered_lines = len(rows)

    def _render_minimal(self, now):
        columns = shutil.get_terminal_size(fallback=(88, 24)).columns
        filled = int(20 * min(1.0, self.done / max(1, self.total)))
        steps = {}
        for task in self.tasks.values():
            if task["phase"] not in IDLE_PHASES and not task["error"]:
                steps[task["phase"]] = steps.get(task["phase"], 0) + 1
        step = ", ".join(f"{name} {count}" for name, count in steps.items()) or "Waiting"
        line = (f"[{'#' * filled}{'-' * (20 - filled)}] {self.done}/{self.total} | "
                f"Failed: {len(self.failed_tasks)} | {step} | ETA: {self.estimate_remaining()}")
        sys.stdout.write("\r\033[2K" + line[:max(20, columns - 1)])
        sys.stdout.flush()
        self.rendered = True

    def _row(self, task, now, columns):
        duration = "--:--"
        if task["started"] is not None:
            end = task["finished"] if task["phase"] == "Done" and task["finished"] is not None else now
            duration = format_clock(end - task["started"])
        limit = max(20, columns - 1)
        if task["error"]:
            row = f"{duration} | {task['type']} | {task['name']} | ERROR: {task['error']}"
            row = f"\033[91m{row[:limit]}\033[0m"
        else:
            name = task["name"]
            if task["detail"]:
                name += f" | Track: {truncate(task['detail'])}"
            status = " | ".join(filter(None, (task["phase"], task["stats"])))
            row = f"#{task['id']} | {duration} | {task['type']} | {status} | {name}"
            row = f"\033[{PHASE_COLORS.get(task['phase'], '37')}m{row[:limit]}\033[0m"
        if task["url"].startswith("https://open.spotify.com/"):
            row = f"\033]8;;{task['url']}\033\\{row}\033]8;;\033\\"
        return row

    def finish(self, success, task_id):
        task = self.tasks.get(task_id)
        if task_id not in self.finished_tasks:
            self.done = min(self.total, self.done + 1)
            self.finished_tasks.add(task_id)
        if task is not None and success:
            if task["started"] is not None:
                self.duration_samples.append(max(0, time.monotonic() - task["started"]))
            task.update(phase="Done", finished=time.monotonic(), detail="", stats="", error=None)
            self.failed_tasks.discard(task_id)
        elif task is not None:
            task.update(phase="Failed", stats="", finished=time.monotonic())
            self.failed_tasks.add(task_id)
        self.update(force=True)

    def estimate_remaining(self):
        if not self.duration_samples:
            return "--:--"
        recent = self.duration_samples[-20:]
        remaining = max(0, self.total - self.done) + len(self.failed_tasks)
        return format_clock(sum(recent) / len(recent) * remaining)

    def report_error(self, task_id, label, error):
        task = self.tasks.get(task_id)
        if task is not None:
            task["name"] = label or task["name"]
            task["error"] = str(error).replace("\n", " ")
        self.update(force=True, task_id=None if self.interactive else task_id)

    def cancel_task(self, task_id):
        task = self.tasks.get(task_id)
        if task is None:
            return
        task.update(phase="Planned", started=None, finished=None, error=None, detail="", stats="")
        self.failed_tasks.discard(task_id)
        self.update(force=True, task_id=task_id)

    def close(self):
        if self.rendered and self.interactive:
            sys.stdout.write("\n")
            sys.stdout.flush()