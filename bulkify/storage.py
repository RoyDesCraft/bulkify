import json
import os
import time
import traceback

from . import config
from .spotify_urls import normalize_url, parse_url, target_url


def log_error(link, attempt, error):
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S %z")
    with config.ERROR_LOG.open("a", encoding="utf-8") as journal:
        journal.write(
            f"[{timestamp}] attempt {attempt}/{config.ATTEMPTS} | {link}\n"
            f"{type(error).__name__}: {error}\n"
            f"{''.join(traceback.format_exception(type(error), error, error.__traceback__))}"
            f"{'-' * 80}\n"
        )


async def capture_diagnostics(page, link, attempt, task_id, error):
    identifier = parse_url(link)[1] or "unknown"
    name = f"{time.strftime('%Y%m%d_%H%M%S')}_task{task_id}_attempt{attempt}_{identifier}"
    config.DIAGNOSTICS_DIR.mkdir(parents=True, exist_ok=True)
    capture = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S %z"),
        "input_url": link,
        "page_url": None,
        "page_title": None,
        "error": str(error),
        "buttons": [],
        "visible_text": "",
        "screenshot": f"{name}.png",
        "html": f"{name}.html",
        "capture_errors": [],
    }
    failures = capture["capture_errors"]
    try:
        capture["page_url"] = page.url
        capture["page_title"] = await page.title()
    except Exception as exc:
        failures.append(f"url/title: {exc}")
    try:
        capture["buttons"] = await page.locator("button").evaluate_all("""buttons => buttons.map((button, index) => ({
            index,
            text: (button.innerText || button.textContent || '').trim(),
            className: typeof button.className === 'string' ? button.className : '',
            disabled: !!button.disabled,
            ariaDisabled: button.getAttribute('aria-disabled'),
            visible: button.getClientRects().length > 0
        }))""")
    except Exception as exc:
        failures.append(f"buttons: {exc}")
    try:
        capture["visible_text"] = (await page.locator("body").inner_text(timeout=5_000))[:20_000]
    except Exception as exc:
        failures.append(f"visible text: {exc}")
    try:
        await page.screenshot(path=str(config.DIAGNOSTICS_DIR / capture["screenshot"]),
                              full_page=False, timeout=10_000)
    except Exception as exc:
        failures.append(f"screenshot: {exc}")
        capture["screenshot"] = None
    try:
        html = await page.content()
        (config.DIAGNOSTICS_DIR / capture["html"]).write_text(html[:5_000_000], encoding="utf-8")
    except Exception as exc:
        failures.append(f"HTML: {exc}")
        capture["html"] = None
    path = config.DIAGNOSTICS_DIR / f"{name}.json"
    path.write_text(json.dumps(capture, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(path)


def save_failures(targets, results):
    processed = set()
    failures = []
    for target, success in zip(targets, results):
        url = normalize_url(target_url(target))
        if success is not None:
            processed.add(url)
        if success is False:
            failures.append(url)
    previous = []
    if config.FAILED_DOWNLOADS.exists():
        previous = [
            line.strip()
            for line in config.FAILED_DOWNLOADS.read_text(encoding="utf-8-sig").splitlines()
            if line.strip() and normalize_url(line.strip()) not in processed
        ]
    combined = list(dict.fromkeys(previous + failures))
    config.FAILED_DOWNLOADS.write_text("".join(f"{url}\n" for url in combined), encoding="utf-8")


def load_checkpoint():
    try:
        tasks = json.loads(config.CHECKPOINT_FILE.read_text(encoding="utf-8")).get("tasks")
        if not isinstance(tasks, list):
            raise ValueError("checkpoint has no task list")
        return tasks
    except (OSError, ValueError) as exc:
        raise ValueError(f"Could not read {config.CHECKPOINT_FILE.name}: {exc}") from exc


def save_checkpoint(tasks):
    if not tasks:
        config.CHECKPOINT_FILE.unlink(missing_ok=True)
        return
    temporary = config.CHECKPOINT_FILE.with_suffix(".tmp")
    temporary.write_text(
        json.dumps({"tasks": tasks}, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, config.CHECKPOINT_FILE)
