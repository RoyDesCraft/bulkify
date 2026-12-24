import json
import re

from .text import music_key


def spotify_date(value):
    if isinstance(value, dict):
        return value.get("isoString") or value.get("year") or value.get("date")
    return value


def duration_seconds(value):
    if isinstance(value, dict):
        value = value.get("totalMilliseconds")
    if not isinstance(value, (int, float)) or value <= 0:
        return None
    return value / 1000


def needs_album(metadata):
    album = str((metadata or {}).get("album") or "").strip()
    title = str((metadata or {}).get("title") or "").strip()
    return (not album or music_key(album) in {"unknown", "unknown album"}
            or bool(title and music_key(album) == music_key(title)))


def walk_json(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk_json(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk_json(child)


def parse_spotify_metadata(payload):
    entity = payload
    for keys in (
        ("props", "pageProps", "state", "data", "entity"),
        ("props", "pageProps", "state", "data", "track"),
        ("entity",),
    ):
        current = payload
        try:
            for key in keys:
                current = current[key]
            if isinstance(current, dict):
                entity = current
                break
        except (KeyError, TypeError):
            continue
    if not isinstance(entity, dict):
        return None
    album_data = entity.get("albumOfTrack") or entity.get("album_of_track") or entity.get("album") or {}
    if isinstance(album_data, dict):
        album = album_data.get("name") or album_data.get("title")
    else:
        album = str(album_data).strip()
    if not album:
        for node in walk_json(payload):
            candidate = node.get("albumOfTrack") or node.get("album_of_track") or node.get("album")
            if isinstance(candidate, dict):
                candidate_name = candidate.get("name") or candidate.get("title")
                if candidate_name:
                    if node.get("name") or node.get("title"):
                        entity = node
                    album_data = candidate
                    album = candidate_name
                    break
    artists_data = entity.get("artists") or entity.get("artistsV2") or []
    if isinstance(artists_data, dict):
        artists_data = artists_data.get("items", [])
    artists = []
    artist_ids = []
    for item in artists_data if isinstance(artists_data, list) else []:
        if isinstance(item, dict):
            name = item.get("name") or (item.get("profile") or {}).get("name")
            if name:
                artists.append(name)
            uri = item.get("uri") or (item.get("profile") or {}).get("uri")
            uri_match = re.search(r"spotify:artist:([A-Za-z0-9]{22})", uri or "")
            if uri_match:
                artist_ids.append(uri_match.group(1))
    title = entity.get("name") or entity.get("title")
    if not title and isinstance(album_data, dict):
        title = album_data.get("trackName")
    artists_text = ", ".join(artists) or entity.get("subtitle")
    related = re.search(r"spotify:artist:([A-Za-z0-9]{22})", entity.get("relatedEntityUri") or "")
    if related:
        artist_ids.append(related.group(1))
    album_artist = None
    date = None
    album_id = None
    if isinstance(album_data, dict):
        album_artist = album_data.get("subtitle") or album_data.get("artist")
        if isinstance(album_artist, dict):
            album_artist = album_artist.get("name")
        date = spotify_date(album_data.get("date") or album_data.get("releaseDate"))
        album_id = album_data.get("id")
        if not album_id:
            album_uri = str(album_data.get("uri") or "")
            album_id = album_uri.rsplit(":", 1)[-1] if album_uri else None
    if not (album or artists or title):
        return None
    return {
        "title": title,
        "artist": artists_text or None,
        "album": album,
        "album_id": album_id,
        "albumartist": album_artist or artists_text or None,
        "date": date or spotify_date(entity.get("releaseDate")),
        "tracknumber": entity.get("trackNumber") or entity.get("track_number"),
        "discnumber": entity.get("discNumber") or entity.get("disc_number"),
        "duration": duration_seconds(entity.get("duration")),
        "artist_ids": list(dict.fromkeys(artist_ids)),
    }


async def fetch_embed_data(session, kind, spotify_id):
    page = await session.context.new_page()
    try:
        await page.goto(f"https://open.spotify.com/embed/{kind}/{spotify_id}",
                        wait_until="domcontentloaded", timeout=25_000)
        script = page.locator("script#__NEXT_DATA__")
        await script.wait_for(state="attached", timeout=15_000)
        content = await script.text_content()
        return json.loads(content) if content else None
    finally:
        await page.close()


async def fetch_duration(session, spotify_id):
    if not spotify_id:
        return None
    try:
        track = await session.spotify.get_track(spotify_id)
        milliseconds = getattr(track, "duration_ms", None)
        if milliseconds:
            return milliseconds / 1000
    except Exception:
        pass
    try:
        payload = await fetch_embed_data(session, "track", spotify_id)
        return (parse_spotify_metadata(payload) or {}).get("duration")
    except Exception:
        return None
