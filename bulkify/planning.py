import asyncio

from . import output
from . import config
from .catalog import spotify_track_album
from .collections_meta import collection_metadata
from .discography import list_discography
from .metadata import fetch_embed_data
from .playlist_artists import playlist_artists
from .resolver import resolve_entry
from .spotify_urls import SPOTIFY_ID_PATTERN, build_url, normalize_url, parse_url, target_url
from .text import music_key


async def artist_name(session, artist_link):
    _, artist_id = parse_url(artist_link)
    if not artist_id:
        return None
    try:
        return (await session.spotify.get_artist(artist_id)).name
    except Exception:
        pass
    try:
        payload = await fetch_embed_data(session, "artist", artist_id)
        entity = payload["props"]["pageProps"]["state"]["data"]["entity"]
        return entity.get("name") or entity.get("title")
    except Exception:
        return None


def _track_target(metadata, artist, album):
    return {
        "url": build_url("track", metadata["spotify_id"]),
        "artist": artist,
        "album": album,
        "metadata": metadata,
    }


async def plan_artist(session, artist_link, progress_range, tracks_only=False):
    start, end = progress_range
    name = await artist_name(session, artist_link)
    albums = await list_discography(session, artist_link, progress_range)
    semaphore = asyncio.Semaphore(config.METADATA_CONCURRENCY)
    done = 0

    async def read_album(url):
        nonlocal done
        async with semaphore:
            try:
                album_meta, index, _ = await collection_metadata(session, url)
            except Exception:
                album_meta, index = None, {}
            done += 1
            percent = start + (end - start) * (0.45 + 0.5 * done / max(1, len(albums)))
            session.report(f"Checking release metadata · {done}/{len(albums)}", percent)
            return url, album_meta, index

    targets = []
    planned = set()
    for url, album_meta, index in await asyncio.gather(*(read_album(url) for url in albums)):
        album = (album_meta or {}).get("album")
        tracks = {
            m["spotify_id"]: m
            for records in index.values() for m in records
            if m.get("spotify_id") and m.get("title") and m.get("artist")
        }
        album_target = {"url": url, "artist": name, "album": album}
        if not tracks:
            if not tracks_only:
                targets.append(album_target)
            continue
        absent = []
        for metadata in tracks.values():
            key = (music_key(metadata["artist"]), music_key(metadata["title"]))
            if key not in session.library.keys:
                absent.append((key, metadata))
        if not absent:
            if not tracks_only:
                targets.append({**album_target, "already_done": True})
            continue
        missing = [(key, metadata) for key, metadata in absent if key not in planned]
        if not missing:
            continue
        if tracks_only:
            targets.extend(_track_target(metadata, name, album) for _, metadata in missing)
        else:
            targets.append(album_target)
        planned.update(key for key, _ in missing)
    session.report(f"Prepared {len(targets)} tasks from {len(albums)} releases", end)
    return targets


async def expand_target(session, link, mode):
    kind, spotify_id = parse_url(link)
    if mode == "all" or kind == "artist":
        return [link]
    if kind == "track":
        if mode == "tracks":
            return [link]
        metadata = await spotify_track_album(session, spotify_id, {}) or {}
        album_id = metadata.get("album_id")
        if album_id and SPOTIFY_ID_PATTERN.fullmatch(str(album_id)):
            return [{
                "url": build_url("album", album_id),
                "artist": metadata.get("artist"),
                "album": metadata.get("album"),
            }]
        return []
    if kind not in {"album", "playlist"}:
        return []
    if mode == "albums" and kind == "album":
        return [link]
    album_meta, index, _ = await collection_metadata(session, link)
    records = [metadata for group in index.values() for metadata in group]
    if mode == "tracks":
        targets = []
        seen = set()
        for metadata in records:
            title, artist = metadata.get("title"), metadata.get("artist")
            key = (music_key(artist), music_key(title))
            if not metadata.get("spotify_id") or not title or not artist:
                continue
            if key in seen or key in session.library.keys:
                continue
            seen.add(key)
            targets.append(_track_target(
                metadata, artist, metadata.get("album") or (album_meta or {}).get("album")
            ))
        return targets
    albums = {}
    for metadata in records:
        album_id = str(metadata.get("album_id") or "")
        if SPOTIFY_ID_PATTERN.fullmatch(album_id):
            albums.setdefault(album_id, {
                "url": build_url("album", album_id),
                "artist": metadata.get("albumartist") or metadata.get("artist"),
                "album": metadata.get("album"),
            })
    return list(albums.values())


def deduplicate_targets(targets):
    unique = {}
    for target in targets:
        url = normalize_url(target_url(target))
        unique.setdefault(url, {**target, "url": url} if isinstance(target, dict) else url)
    return list(unique.values())


async def plan_entries(session, entries, only, expand_playlists):
    targets = []
    session.report(f"Reading {len(entries)} input entries", 32)
    for position, entry in enumerate(entries):
        start = 32 + 58 * position / max(1, len(entries))
        end = 32 + 58 * (position + 1) / max(1, len(entries))
        try:
            link = await resolve_entry(session, entry)
        except Exception as exc:
            output.show(f"[WARN] Skipping input '{entry}': {exc}")
            session.report("Skipping invalid input", end)
            continue
        kind, _ = parse_url(link)
        if kind == "artist":
            session.report("Scanning artist discography", start)
            targets.extend(await plan_artist(session, link, (start, end), only == "tracks"))
        elif kind == "playlist" and expand_playlists:
            try:
                artists = await playlist_artists(session, link)
                if not artists:
                    output.info("[WARN] No artists found; using the playlist download instead.")
                    targets.append(link)
                step = (end - start) / max(1, len(artists))
                for number, artist in enumerate(artists):
                    bounds = (start + step * number, start + step * (number + 1))
                    targets.extend(await plan_artist(session, artist, bounds, only == "tracks"))
            except Exception as exc:
                output.info(f"[WARN] Could not read playlist artists ({exc}); using the playlist download instead.")
                targets.append(link)
        else:
            targets.extend(await expand_target(session, link, only))
        session.report(f"Prepared input {position + 1}/{len(entries)}", end)
    if only == "albums":
        targets = [t for t in targets if parse_url(target_url(t))[0] == "album"]
    return targets
