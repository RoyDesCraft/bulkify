import re
from urllib.parse import urlparse

SPOTIFY_ID_PATTERN = re.compile(r"^[A-Za-z0-9]{22}$")
KINDS = {"track", "album", "playlist", "artist"}


def normalize_url(link):
    parsed = urlparse(link.strip())
    if parsed.hostname not in {"open.spotify.com", "www.open.spotify.com"}:
        return link.strip()
    parts = [part for part in parsed.path.split("/") if part]
    if parts and re.fullmatch(r"intl-[a-z]{2}(?:-[a-z]{2})?", parts[0], re.I):
        parts.pop(0)
    if len(parts) >= 2 and parts[0] in KINDS:
        return f"https://open.spotify.com/{parts[0]}/{parts[1]}"
    return link.strip()


def parse_url(link):
    match = re.search(r"open\.spotify\.com/(track|album|playlist|artist)/([A-Za-z0-9]+)", normalize_url(link))
    if not match or not SPOTIFY_ID_PATTERN.fullmatch(match.group(2)):
        return None, None
    return match.group(1), match.group(2)


def build_url(kind, spotify_id):
    return f"https://open.spotify.com/{kind}/{spotify_id}"


def target_url(target):
    return target["url"] if isinstance(target, dict) else target
