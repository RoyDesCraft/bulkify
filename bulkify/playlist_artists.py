import re

from . import output
from .metadata import fetch_embed_data, parse_spotify_metadata, walk_json
from .spotify_urls import SPOTIFY_ID_PATTERN, build_url, normalize_url, parse_url


def _ids_from_item(item):
    nested = (item.get("track") or item.get("trackOfTrack") or item) if isinstance(item, dict) else {}
    yield from (parse_spotify_metadata(nested) or {}).get("artist_ids", [])
    for node in walk_json(nested):
        uri = node.get("uri") or (node.get("profile") or {}).get("uri")
        match = re.search(r"spotify:artist:([A-Za-z0-9]{22})", uri or "")
        if match:
            yield match.group(1)
        artists = node.get("artists") or node.get("artistsV2") or []
        if isinstance(artists, dict):
            artists = artists.get("items") or []
        for artist in artists if isinstance(artists, list) else []:
            if isinstance(artist, dict) and SPOTIFY_ID_PATTERN.fullmatch(str(artist.get("id"))):
                yield str(artist["id"])


async def playlist_artists(session, playlist_link):
    kind, spotify_id = parse_url(playlist_link)
    if kind != "playlist":
        return []
    artists = {}
    try:
        playlist = await session.spotify.get_playlist(spotify_id, max_tracks=None)
        for entry in playlist.tracks:
            for artist in getattr(getattr(entry, "track", entry), "artists", ()):
                if getattr(artist, "id", None):
                    artists[artist.id] = None
        if artists:
            return [build_url("artist", artist_id) for artist_id in artists]
    except Exception as exc:
        output.info(f"[WARN] Direct playlist lookup failed; using embed fallback: {exc}")
    payload = await fetch_embed_data(session, "playlist", spotify_id)
    entity = payload["props"]["pageProps"]["state"]["data"]["entity"]
    tracks = entity.get("trackList") or entity.get("tracks") or []
    if isinstance(tracks, dict):
        tracks = tracks.get("items") or tracks.get("tracks") or []
    for item in tracks:
        artists.update(dict.fromkeys(_ids_from_item(item)))
    page = await session.context.new_page()
    try:
        await page.goto(normalize_url(playlist_link), wait_until="domcontentloaded", timeout=30_000)
        stable = 0
        while stable < 4:
            hrefs = await page.eval_on_selector_all("a[href*='/artist/']", "els => els.map(e => e.href)")
            before = len(artists)
            for href in hrefs:
                match = re.search(r"/artist/([A-Za-z0-9]{22})", href or "")
                if match:
                    artists[match.group(1)] = None
            stable = stable + 1 if len(artists) == before else 0
            await page.mouse.wheel(0, 2200)
            await page.wait_for_timeout(700)
    except Exception as exc:
        output.info(f"[WARN] Could not read artist links from Spotify: {exc}")
    finally:
        await page.close()
    return [build_url("artist", artist_id) for artist_id in artists]
