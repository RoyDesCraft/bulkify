import re

from . import output
from .metadata import duration_seconds, fetch_embed_data, parse_spotify_metadata, spotify_date
from .spotify_urls import parse_url
from .text import music_key


async def _from_client(session, kind, spotify_id):
    if kind == "album":
        entity = await session.spotify.get_album(spotify_id)
        names = ", ".join(a.name for a in entity.artists if getattr(a, "name", None)) or "Unknown Artist"
        album_meta = {
            "artist": names,
            "albumartist": names,
            "album": entity.name,
            "date": spotify_date(entity.release_date),
        }
        tracks = entity.tracks
    else:
        entity = await session.spotify.get_playlist(spotify_id, max_tracks=None)
        album_meta = None
        tracks = [getattr(item, "track", item) for item in entity.tracks]
    common = album_meta or {}
    index = {}
    for position, track in enumerate(tracks, 1):
        track_id = getattr(track, "id", None)
        title = getattr(track, "name", None)
        artist = ", ".join(a.name for a in getattr(track, "artists", ()) if getattr(a, "name", None))
        if not track_id or not title or not artist:
            continue
        album = getattr(track, "album", None)
        milliseconds = getattr(track, "duration_ms", None)
        index.setdefault(music_key(title), []).append({
            "title": title,
            "artist": artist,
            "album": getattr(album, "name", None) or common.get("album"),
            "album_id": getattr(album, "id", None) or (spotify_id if kind == "album" else None),
            "albumartist": common.get("albumartist") or artist,
            "date": spotify_date(getattr(track, "release_date", None)) or common.get("date"),
            "tracknumber": getattr(track, "track_number", None) or (position if kind == "album" else None),
            "duration": milliseconds / 1000 if milliseconds else None,
            "spotify_id": track_id,
        })
    return album_meta, index, entity.name


async def _from_embed(session, kind, spotify_id):
    payload = await fetch_embed_data(session, kind, spotify_id)
    entity = payload["props"]["pageProps"]["state"]["data"]["entity"]
    name = entity.get("name") or entity.get("title") or entity.get("subtitle")
    album_meta = None
    if kind == "album":
        album_meta = {
            "artist": entity.get("subtitle") or "Unknown Artist",
            "albumartist": entity.get("subtitle") or "Unknown Artist",
            "album": entity.get("name") or entity.get("title"),
            "date": spotify_date(entity.get("releaseDate") or entity.get("date")),
        }
    tracks = entity.get("trackList") or entity.get("tracks") or []
    if isinstance(tracks, dict):
        tracks = tracks.get("items") or tracks.get("tracks") or []
    index = {}
    for position, item in enumerate(tracks, 1):
        if not isinstance(item, dict):
            continue
        uri = item.get("uri", "")
        nested = item if uri else item.get("track") or item.get("trackOfTrack") or item
        uri = uri or nested.get("uri", "")
        match = re.search(r"spotify:track:([A-Za-z0-9]{22})", uri)
        if not match:
            continue
        metadata = parse_spotify_metadata(nested) or {"title": None, "artist": None}
        metadata["spotify_id"] = match.group(1)
        metadata["duration"] = metadata.get("duration") or duration_seconds(nested.get("duration"))
        if kind == "album":
            metadata["tracknumber"] = metadata.get("tracknumber") or position
            if not metadata.get("album"):
                metadata.update({k: v for k, v in album_meta.items() if v})
        if metadata.get("title") and metadata.get("artist"):
            index.setdefault(music_key(metadata["title"]), []).append(metadata)
    return album_meta, index, name


async def collection_metadata(session, link):
    kind, spotify_id = parse_url(link)
    if kind not in {"album", "playlist"}:
        return None, {}, None
    try:
        result = await _from_client(session, kind, spotify_id)
        if result[1]:
            return result
    except Exception as exc:
        output.info(f"[WARN] SpotifyScraper collection lookup failed; using embed fallback: {exc}")
    try:
        return await _from_embed(session, kind, spotify_id)
    except Exception:
        return None, {}, None
