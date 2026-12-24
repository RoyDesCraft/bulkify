import difflib
import re

from .spotify_urls import build_url, normalize_url, parse_url
from .text import music_key


async def resolve_entry(session, entry):
    entry = entry.strip()
    if parse_url(entry)[0]:
        return normalize_url(entry)
    types = ("artist", "album", "track", "playlist")
    prefix = re.match(r"^(artist|album|track|playlist)\s*:\s*(.+)$", entry, re.I)
    query = entry
    if prefix:
        types = (prefix.group(1).lower(),)
        query = prefix.group(2).strip()
    results = await session.spotify.search(query, types=types, limit=10)
    candidates = []
    for kind in types:
        for item in getattr(results, f"{kind}s", ()):
            name, item_id = getattr(item, "name", ""), getattr(item, "id", None)
            if not name or not item_id:
                continue
            exact = music_key(name) == music_key(query)
            similarity = difflib.SequenceMatcher(None, music_key(query), music_key(name)).ratio()
            candidates.append((exact, similarity, kind, item))
    if not candidates:
        raise ValueError(f"No Spotify result found for: {entry}")
    candidates.sort(key=lambda result: (result[0], result[1]), reverse=True)
    best = candidates[0]
    ties = [c for c in candidates if c[0] == best[0] and abs(c[1] - best[1]) < 0.02]
    if len(ties) > 1 and not best[0] and not prefix:
        raise ValueError(f"Ambiguous search for '{entry}'; use artist:, album: or track:")
    _, _, kind, item = best
    session.report(f"Resolved {kind}: {item.name}")
    return build_url(kind, item.id)
