from .metadata import fetch_embed_data, needs_album, parse_spotify_metadata, spotify_date
from .text import music_key


async def _cached(session, source, metadata, search):
    title = str(metadata.get("title") or "").strip()
    artist = str(metadata.get("artist") or "").strip()
    if not title or not artist:
        return None
    cache_key = (source, music_key(title), music_key(artist))
    async with session.catalog_lock:
        if cache_key not in session.catalog_cache:
            try:
                result = await search(session, metadata, title, artist)
            except Exception:
                result = None
            session.catalog_cache[cache_key] = result
        return session.catalog_cache[cache_key]


async def _search_apple(session, metadata, title, artist):
    response = await session.context.request.get(
        "https://itunes.apple.com/search",
        params={"term": f"{artist} {title}", "entity": "song", "limit": 25, "country": "us"},
        timeout=20_000,
    )
    songs = (await response.json()).get("results") or [] if response.ok else []
    for song in songs:
        if (music_key(song.get("trackName")) == music_key(title)
                and music_key(artist) in music_key(song.get("artistName"))
                and song.get("collectionName")):
            return {
                "title": song.get("trackName") or title,
                "artist": song.get("artistName") or artist,
                "album": song.get("collectionName"),
                "albumartist": song.get("artistName") or artist,
                "date": str(song.get("releaseDate") or metadata.get("date") or "")[:10] or None,
            }
    return None


async def _search_deezer(session, metadata, title, artist):
    response = await session.context.request.get(
        "https://api.deezer.com/search/track",
        params={"q": f'artist:"{artist}" track:"{title}"', "limit": 10},
        timeout=20_000,
    )
    if not response.ok:
        return None
    for track in (await response.json()).get("data") or []:
        performer = (track.get("artist") or {}).get("name")
        album = track.get("album") or {}
        if (music_key(track.get("title")) == music_key(title)
                and music_key(artist) in music_key(performer)
                and album.get("title")):
            return {
                "title": track.get("title") or title,
                "artist": performer or artist,
                "album": album.get("title"),
                "albumartist": performer or artist,
                "date": album.get("release_date") or metadata.get("date"),
            }
    return None


async def spotify_track_album(session, spotify_id, metadata):
    if not spotify_id:
        return None
    try:
        track = await session.spotify.get_track(spotify_id)
        artists = ", ".join(a.name for a in track.artists if getattr(a, "name", None))
        album = getattr(track, "album", None)
        if getattr(album, "name", None):
            return {
                "title": track.name,
                "artist": artists or metadata.get("artist"),
                "album": album.name,
                "album_id": getattr(album, "id", None),
                "albumartist": artists or metadata.get("artist"),
                "date": spotify_date(getattr(track, "release_date", None)),
                "tracknumber": getattr(track, "track_number", None),
                "spotify_id": track.id,
            }
        return None
    except Exception:
        pass
    try:
        payload = await fetch_embed_data(session, "track", spotify_id)
        result = parse_spotify_metadata(payload) if payload else None
        return result if result and result.get("album") else None
    except Exception:
        return None


async def find_album(session, metadata, spotify_id):
    fallback = await _cached(session, "apple", metadata, _search_apple)
    if not fallback or needs_album(fallback):
        fallback = await _cached(session, "deezer", metadata, _search_deezer)
    if not fallback or needs_album(fallback):
        fallback = await spotify_track_album(session, spotify_id, metadata)
    return fallback if fallback and not needs_album(fallback) else None
