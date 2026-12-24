from pathlib import Path

from mutagen import File as MutagenFile

from . import output
from .text import sanitize

WRITABLE_TAGS = ("title", "artist", "album", "albumartist", "date", "tracknumber", "discnumber")


def read_tag(path, *names):
    try:
        audio = MutagenFile(path, easy=True)
        tags = audio.tags if audio is not None else None
        for name in names:
            values = tags.get(name) if tags else None
            if values:
                value = values[0] if isinstance(values, (list, tuple)) else values
                if str(value).strip():
                    return str(value).strip()
    except Exception:
        pass
    return None


def read_audio_info(path):
    artist = read_tag(path, "albumartist", "album artist", "artist") or "Unknown Artist"
    album = read_tag(path, "album") or "Unknown Album"
    return sanitize(artist), sanitize(album), read_tag(path, "title")


def audio_duration(path):
    try:
        audio = MutagenFile(path)
        length = float(audio.info.length)
        return length if length > 0 else None
    except Exception:
        return None


def write_metadata(path, metadata, remove_missing=False):
    if not metadata:
        return False
    try:
        audio = MutagenFile(path, easy=True)
        if audio is None:
            output.info(f"[WARN] Unsupported audio format; tags were not changed: {Path(path).name}")
            return False
        if audio.tags is None:
            audio.add_tags()
        modified = False
        for key in WRITABLE_TAGS:
            value = metadata.get(key)
            try:
                if value is None or str(value).strip() == "":
                    if remove_missing and key in audio:
                        del audio[key]
                        modified = True
                    continue
                audio[key] = [str(value)]
                modified = True
            except (KeyError, TypeError, ValueError):
                continue
        if modified:
            audio.save()
        return modified
    except Exception as exc:
        output.info(f"[WARN] Could not write tags for {Path(path).name}: {exc}")
        return False
