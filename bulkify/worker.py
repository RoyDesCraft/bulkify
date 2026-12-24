import asyncio
import tempfile
import time
import traceback
from pathlib import Path

from . import config, output
from .collections_meta import collection_metadata
from .postprocess import process_file, process_zip
from .site import dismiss_continue_popup, request_download
from .spotify_urls import parse_url
from .storage import log_error
from .text import album_label, sanitize, track_label, truncate


async def save_download(download, destination, progress, task_id):
    task = asyncio.create_task(download.save_as(destination))
    while not task.done():
        await asyncio.wait({task}, timeout=1.0)
        if not task.done():
            progress.update(phase="Downloading", task_id=task_id)
    await task


async def handle_download(session, download, target, collection, task_id, progress):
    album_meta, index, _ = collection
    name = sanitize(download.suggested_filename)
    started = time.monotonic()
    if name.lower().endswith(".zip"):
        zip_path = session.library.root / f"_{task_id:03d}_{name}"
        await save_download(download, zip_path, progress, task_id)
        await process_zip(session, zip_path, index, album_meta, progress, task_id)
        return
    with tempfile.TemporaryDirectory(dir=session.library.root) as temporary:
        path = Path(temporary) / name
        await save_download(download, path, progress, task_id)
        elapsed = time.monotonic() - started
        if elapsed < config.MIN_TRACK_DOWNLOAD_DISPLAY:
            await asyncio.sleep(config.MIN_TRACK_DOWNLOAD_DISPLAY - elapsed)
        spotify_id = parse_url(target["url"])[1]
        await process_file(session, path, spotify_id, progress, task_id, target.get("metadata"))


def describe_target(target, collection, progress, task_id):
    album_meta, _, collection_name = collection
    kind, spotify_id = parse_url(target["url"])
    label = (album_meta or {}).get("album") or collection_name or target.get("album")
    artist = target.get("artist") or (album_meta or {}).get("artist")
    if kind == "track":
        metadata = target.get("metadata") or {}
        shown = track_label(metadata.get("artist") or artist, metadata.get("title") or label,
                            metadata.get("album") or label) or spotify_id or target["url"]
    elif label:
        shown = album_label(artist, label) if artist else truncate(label)
    else:
        shown = None
    if shown:
        progress.update(current=shown, phase="Starting", task_id=task_id)
    return f"{artist} — {label or target['url']}" if artist else str(label or target["url"])


async def process_target(session, target, semaphore, task_id, progress):
    target = target if isinstance(target, dict) else {"url": target}
    if target.get("already_done"):
        return True
    async with semaphore:
        link = target["url"]
        progress.update(phase="Starting", force=True, task_id=task_id)
        collection = await collection_metadata(session, link)
        description = describe_target(target, collection, progress, task_id)
        for attempt in range(1, config.ATTEMPTS + 1):
            page = await session.context.new_page()
            stop = asyncio.Event()
            popup = asyncio.create_task(dismiss_continue_popup(page, stop))
            try:
                download = await request_download(page, link, attempt, progress, task_id)
                progress.update(phase="Downloading", force=True, task_id=task_id)
                await handle_download(session, download, target, collection, task_id, progress)
                progress.finish(True, task_id)
                return True
            except Exception as error:
                try:
                    log_error(link, attempt, error)
                except Exception as logging_error:
                    print(f"[ERROR] Could not write error log {config.ERROR_LOG}: {logging_error}")
                progress.report_error(task_id, description, error)
                output.detail(traceback.format_exc())
                if attempt < config.ATTEMPTS:
                    await asyncio.sleep(1.5 * attempt)
                    progress.update(current=description, phase="Starting", force=True, task_id=task_id)
            finally:
                stop.set()
                popup.cancel()
                try:
                    await popup
                except asyncio.CancelledError:
                    pass
                await page.close()
        progress.finish(False, task_id)
        return False
