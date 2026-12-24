import asyncio
import re

from . import config
from .storage import capture_diagnostics

DOWNLOAD_LABEL = re.compile(r"^\s*Download\s+(MP3|ZIP)\s*$", re.I)

BARS_SCRIPT = """items => items.map(item => ({
    label: item.getAttribute('aria-label') || item.getAttribute('aria-valuetext') || '',
    value: item.getAttribute('aria-valuenow') || item.value || '',
    max: item.getAttribute('aria-valuemax') || item.max || '',
    text: (item.innerText || item.textContent || '').trim(),
    width: item.firstElementChild ? item.firstElementChild.style.width : ''
}))"""


async def dismiss_continue_popup(page, stop):
    button = page.get_by_role("button", name="Continue", exact=True)
    while not stop.is_set():
        try:
            await button.wait_for(state="visible", timeout=500)
            await button.click(timeout=2_000)
        except Exception:
            if not stop.is_set():
                await asyncio.sleep(0.2)


async def is_visible_soon(locator, timeout=1_000):
    try:
        await locator.wait_for(state="visible", timeout=timeout)
        return True
    except Exception:
        return False


async def wait_for_button(locator, page, stage, timeout_ms, progress, task_id):
    loop = asyncio.get_running_loop()
    started = loop.time()
    while not await is_visible_soon(locator, 900):
        if (loop.time() - started) * 1000 > timeout_ms:
            try:
                buttons = await page.locator("button").all_inner_texts()
            except Exception:
                buttons = []
            raise TimeoutError(f"{stage} button not found or inactive; buttons: {buttons}")
        progress.update(phase=stage, task_id=task_id)
        await asyncio.sleep(0.2)


def parse_bar_percent(bar):
    value = str(bar.get("value") or "").strip()
    maximum = str(bar.get("max") or "").strip()
    if value.endswith("%"):
        return value
    if value and maximum:
        try:
            return f"{round(100 * float(value) / float(maximum))}%"
        except (ValueError, ZeroDivisionError):
            pass
    match = re.search(r"(\d{1,3})\s*%", str(bar.get("text") or bar.get("label") or ""))
    if match:
        return f"{match.group(1)}%"
    match = re.search(r"width:\s*(\d{1,3}(?:\.\d+)?)%", str(bar.get("width") or ""))
    return f"{round(float(match.group(1)))}%" if match else None


def parse_progress(body, bars):
    downloaded = re.search(r"Downloaded:\s*(\d+\s*/\s*\d+)", body)
    overall = re.search(r"Overall ZIP progress\s*(\d+)\s*%", body)
    song = re.search(r"Downloading Song\s*:\s*([^\n]+)", body)
    if not (downloaded or overall or song):
        return (parse_bar_percent(bars[-1]) if bars else None) or "", ""
    stats = []
    title = ""
    if overall:
        stats.append(f"ZIP {overall.group(1)}%")
    if downloaded:
        stats.append(downloaded.group(1).replace(" ", ""))
    if song:
        title = song.group(1).strip()
        inline = re.search(r"\s*(\d{1,3})\s*%$", title)
        percent = inline or re.match(r"\s*(\d+)\s*%", body[song.end():])
        if inline:
            title = title[:inline.start()]
        if percent:
            stats.append(f"Song {percent.group(1)}%")
    return " · ".join(stats), title


class DownloadButtonClicker:
    def __init__(self, page):
        self.page = page
        self.last_click = None

    async def tick(self, now):
        if self.last_click is not None and now - self.last_click < 10:
            return
        try:
            buttons = self.page.get_by_role("button", name=DOWNLOAD_LABEL)
            for position in reversed(range(await buttons.count())):
                button = buttons.nth(position)
                if await button.is_visible() and await button.is_enabled():
                    self.last_click = now
                    await button.click(delay=100, timeout=5_000)
                    return
        except Exception:
            return


async def wait_for_download_event(page, waiter, progress, task_id):
    loop = asyncio.get_running_loop()
    started = loop.time()
    last_state = None
    idle_timeout = config.DOWNLOAD_EVENT_TIMEOUT / 1000
    hard_deadline = started + config.CONVERSION_TIMEOUT / 1000
    deadline = started + idle_timeout
    manager_seen = False
    clicker = DownloadButtonClicker(page)
    try:
        while True:
            done, _ = await asyncio.wait({waiter}, timeout=1)
            if done:
                return await waiter
            try:
                body = await page.locator("body").inner_text(timeout=1_000)
            except Exception:
                body = ""
            if re.search(r"something went wrong\. please try again later", body, re.I):
                failed = re.search(r"Failed at\s+([^\n]+)", body, re.I)
                title = failed.group(1).strip() if failed else "unknown item"
                raise RuntimeError(f"Downloader site failed to prepare {title}")
            try:
                bars = await page.locator('[role="progressbar"], progress').evaluate_all(BARS_SCRIPT)
            except Exception:
                bars = []
            now = loop.time()
            if "Download Manager" in body and not manager_seen:
                manager_seen = True
                idle_timeout = config.DOWNLOAD_MANAGER_TIMEOUT / 1000
                hard_deadline = started + max(config.CONVERSION_TIMEOUT, config.DOWNLOAD_MANAGER_TIMEOUT * 4) / 1000
                deadline = min(hard_deadline, now + idle_timeout)
            stats, title = parse_progress(body, bars)
            if (stats or title) and (stats, title) != last_state:
                progress.update(phase="Converting", stats=stats, detail=title or None, task_id=task_id)
                last_state = stats, title
                deadline = min(hard_deadline, now + idle_timeout)
            await clicker.tick(now)
            if now >= deadline:
                raise TimeoutError(
                    f'Timeout after {int((now - started) * 1000)}ms without progress while waiting for event "download"'
                )
    finally:
        await cancel_waiter(waiter)


async def cancel_waiter(waiter):
    if waiter.done():
        return
    waiter.cancel()
    try:
        await waiter
    except asyncio.CancelledError:
        pass


async def _click_and_wait(page, button, progress, task_id):
    waiter = asyncio.create_task(page.wait_for_event("download", timeout=0))
    try:
        await button.click(delay=100, timeout=config.FINAL_CLICK_TIMEOUT)
        progress.update(phase="Converting", force=True, task_id=task_id)
        return await wait_for_download_event(page, waiter, progress, task_id)
    finally:
        await cancel_waiter(waiter)


async def request_download(page, link, attempt, progress, task_id):
    await page.goto(config.SITE_URL, wait_until="domcontentloaded", timeout=60_000)
    field = page.get_by_placeholder("Paste link or search for a song")
    await field.wait_for(state="visible", timeout=20_000)
    await field.fill(link, timeout=15_000)
    await field.press("Enter", timeout=15_000)
    convert_button = page.get_by_role("button", name=DOWNLOAD_LABEL).first
    final_button = page.locator("button.w-full").filter(has_text=DOWNLOAD_LABEL).last
    if not await is_visible_soon(final_button):
        await wait_for_button(convert_button, page, "Starting", config.RESULT_TIMEOUT, progress, task_id)
        if not await is_visible_soon(final_button):
            await convert_button.click(delay=100, timeout=30_000)
            progress.update(phase="Converting", task_id=task_id)
            await wait_for_button(final_button, page, "Converting",
                                  config.CONVERSION_TIMEOUT, progress, task_id)
    progress.update(phase="Converting", task_id=task_id)
    try:
        return await _click_and_wait(page, final_button, progress, task_id)
    except Exception as error:
        if 'waiting for event "download"' not in str(error):
            raise
        path = await capture_diagnostics(page, link, attempt, task_id, error)
        raise RuntimeError(f"No browser download event after final click; diagnostics: {path}") from error