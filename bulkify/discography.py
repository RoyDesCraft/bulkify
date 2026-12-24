import asyncio
import re

from . import output
from .spotify_urls import build_url, parse_url

SCROLL_SCRIPT = """() => {
    let node = document.querySelector('a[href*="/album/"]');
    let scroller = null;
    while (node && node !== document.body && node !== document.documentElement) {
        const style = getComputedStyle(node);
        if (node.scrollHeight > node.clientHeight + 20 && /(auto|scroll|overlay)/.test(style.overflowY)) {
            scroller = node;
            break;
        }
        node = node.parentElement;
    }
    scroller = scroller || document.scrollingElement || document.documentElement;
    const before = scroller.scrollTop;
    const step = Math.max(450, Math.floor(scroller.clientHeight * 0.55));
    scroller.scrollTop = Math.min(scroller.scrollHeight, before + step);
    scroller.dispatchEvent(new Event('scroll', { bubbles: true }));
    return {
        moved: scroller.scrollTop > before,
        bottom: scroller.scrollTop + scroller.clientHeight >= scroller.scrollHeight - 8
    };
}"""


async def _album_ids(page):
    hrefs = await page.eval_on_selector_all(
        "a[href*='/album/']", "els => els.map(e => e.getAttribute('href'))"
    )
    return list(dict.fromkeys(
        match.group(1) for href in hrefs
        if (match := re.search(r"/album/([A-Za-z0-9]+)", href or ""))
    ))


async def _scan_page(session, artist_id, start, end):
    page = await session.context.new_page()
    found = {}
    loop = asyncio.get_running_loop()

    def report(stage):
        percent = start + (end - start) * 0.45 * min(1, len(found) / 12)
        session.report(f"{stage} · {len(found)} releases", percent)

    try:
        report("Opening Spotify discography")
        await page.goto(
            f"https://open.spotify.com/intl-fr/artist/{artist_id}/discography/all",
            wait_until="domcontentloaded", timeout=60_000,
        )
        deadline = loop.time() + 12
        while loop.time() < deadline and not await _album_ids(page):
            report("Waiting for Spotify release links")
            await page.wait_for_timeout(500)
        started = last_new = loop.time()
        while loop.time() - started < 360:
            report("Scrolling Spotify discography")
            before = len(found)
            visible = await _album_ids(page)
            found.update(dict.fromkeys(visible))
            state = await page.evaluate(SCROLL_SCRIPT)
            if state.get("moved") and not state.get("bottom"):
                for _ in range(8):
                    await page.wait_for_timeout(250)
                    current = await _album_ids(page)
                    found.update(dict.fromkeys(current))
                    if set(current) - set(visible):
                        break
            if len(found) > before:
                last_new = loop.time()
            if state.get("bottom") and loop.time() - last_new >= 15:
                break
            await page.wait_for_timeout(900)
    finally:
        await page.close()
    return [build_url("album", album_id) for album_id in found]


async def list_discography(session, artist_link, progress_range):
    start, end = progress_range
    _, artist_id = parse_url(artist_link)
    if not artist_id:
        return []
    try:
        releases = await session.spotify.get_discography(artist_id)
        urls = list(dict.fromkeys(
            build_url("album", release.id) for release in releases if getattr(release, "id", None)
        ))
        session.report(f"Found {len(urls)} releases", start + (end - start) * 0.4)
        return urls
    except Exception as exc:
        output.info(f"[WARN] Direct discography lookup failed; falling back to page scan: {exc}")
    return await _scan_page(session, artist_id, start, end)
