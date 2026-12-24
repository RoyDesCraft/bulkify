import re
import unicodedata


def music_key(text):
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def sanitize(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(name)).strip().rstrip(".")
    return name or "Unknown"


def truncate(value, limit=20):
    value = str(value or "").strip()
    if len(value) <= limit:
        return value
    return value[:limit - 3].rstrip() + "..."


def track_label(artist, title, album):
    label = " - ".join(part for part in (truncate(artist), truncate(title)) if part)
    album = truncate(album)
    return f"{label} ({album})" if label and album else label or album


def album_label(artist, album):
    return " - ".join(part for part in (truncate(artist), truncate(album)) if part)


def format_clock(seconds):
    seconds = int(seconds)
    return f"{seconds // 60:02d}:{seconds % 60:02d}"
