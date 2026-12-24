import asyncio

from . import output
from . import config
from .integrity import is_suspect, is_truncated
from .library import rename_from_title
from .metadata import fetch_duration
from .postprocess import clean_stem
from .spotify_urls import build_url
from .storage import load_checkpoint, save_checkpoint
from .tags import audio_duration, read_tag
from .text import music_key, sanitize


def rename_files(library, dry_run):
    renamed = 0
    for path in library.files():
        title = read_tag(path, "title")
        artist = read_tag(path, "artist", "albumartist") or ""
        wanted = sanitize(title or clean_stem(path, artist))
        current = path.stem
        if current.casefold() == wanted.casefold():
            continue
        suffix = current[len(wanted):] if current.casefold().startswith(wanted.casefold()) else None
        if suffix and suffix.startswith(" (") and suffix[2:-1].isdigit() and suffix.endswith(")"):
            continue
        output.info(f"[RENAME] {path.name} -> {wanted}{path.suffix}")
        if not dry_run:
            rename_from_title(path, wanted)
        renamed += 1
    return renamed


async def find_track(session, path):
    title = read_tag(path, "title") or path.stem
    artist = read_tag(path, "artist", "albumartist")
    if not artist:
        return None
    results = await session.spotify.search(f"{artist} {title}", types=("track",), limit=10)
    matches = []
    for item in getattr(results, "tracks", ()):
        if music_key(getattr(item, "name", "")) != music_key(title) or not getattr(item, "id", None):
            continue
        track = await session.spotify.get_track(item.id)
        performers = [a.name for a in track.artists if getattr(a, "name", None)]
        if not any(music_key(name) and music_key(name) in music_key(artist) for name in performers):
            continue
        matches.append({
            "spotify_id": item.id,
            "title": track.name,
            "artist": ", ".join(performers),
            "album": read_tag(path, "album") or getattr(getattr(track, "album", None), "name", None),
            "duration": await fetch_duration(session, item.id),
        })
    actual = audio_duration(path)
    for match in matches:
        if match["duration"] and abs(match["duration"] - actual) <= config.DURATION_TOLERANCE_SECONDS:
            return match
    return matches[0] if matches else None


async def plan_repairs(session, dry_run=False):
    renamed = rename_files(session.library, dry_run)
    suspects = [path for path in session.library.files() if is_suspect(path)]
    targets = {}
    unresolved = []
    broken = []
    semaphore = asyncio.Semaphore(config.METADATA_CONCURRENCY)
    checked = 0

    async def check(path):
        nonlocal checked
        async with semaphore:
            try:
                match = await find_track(session, path)
            except Exception as exc:
                output.info(f"\n[WARN] Lookup failed for {path.name}: {exc}")
                match = None
            checked += 1
            session.report(f"Checking short tracks · {checked}/{len(suspects)}", 40 + 50 * checked / len(suspects))
            return path, match

    for path, match in await asyncio.gather(*(check(path) for path in suspects)):
        if not match or not match["duration"]:
            unresolved.append(path)
            continue
        if not is_truncated(path, match["duration"]):
            output.detail(f"[OK] {path.name} matches its Spotify duration")
            continue
        output.info(f"\n[TRUNCATED] {path.name} ({audio_duration(path):.1f}s instead of {match['duration']:.1f}s)")
        url = build_url("track", match["spotify_id"])
        targets[url] = {"url": url, "artist": match["artist"], "album": match["album"], "metadata": match}
        broken.append(path)
    for path in unresolved:
        output.info(f"\n[KEPT] Could not verify on Spotify: {path}")
    output.show(f"\nRepair scan: {renamed} to rename, {len(targets)} to re-download, {len(unresolved)} unverified")
    if not dry_run:
        if broken:
            pending = load_checkpoint() if config.CHECKPOINT_FILE.is_file() else []
            save_checkpoint(pending + list(targets.values()))
            for path in broken:
                path.unlink(missing_ok=True)
        session.library.index()
    return list(targets.values())
