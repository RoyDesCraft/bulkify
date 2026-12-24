import shutil
from pathlib import Path

from . import config
from .integrity import is_suspect
from .tags import read_tag
from .text import music_key, sanitize


def audio_key(path):
    artist = read_tag(path, "artist") or read_tag(path, "albumartist")
    title = read_tag(path, "title")
    if title:
        return music_key(artist), music_key(title)
    return "", music_key(Path(path).stem)


def unique_path(candidate):
    target = candidate
    counter = 1
    while target.exists():
        target = candidate.with_name(f"{candidate.stem} ({counter}){candidate.suffix}")
        counter += 1
    return target


def move_unique(source, directory):
    directory.mkdir(parents=True, exist_ok=True)
    target = unique_path(directory / source.name)
    shutil.move(str(source), str(target))
    return target


def rename_from_title(path, title):
    path = Path(path)
    title = str(title or "").strip()
    if not title:
        return path
    stem = sanitize(title)
    if stem.casefold() == path.stem.casefold():
        return path
    target = unique_path(path.with_name(f"{stem}{path.suffix}"))
    path.rename(target)
    return target


class Library:
    def __init__(self, root=None):
        self.root = root or config.MUSIC_DIR
        self.keys = set()
        self.broken = {}

    def files(self):
        if not self.root.exists():
            return []
        return [
            path for path in self.root.rglob("*")
            if path.is_file() and path.suffix.lower() in config.AUDIO_EXTENSIONS
        ]

    def index(self):
        self.keys.clear()
        self.broken.clear()
        for path in self.files():
            key = audio_key(path)
            if not key[1]:
                continue
            if is_suspect(path):
                self.broken.setdefault(key, []).append(path)
            else:
                self.keys.add(key)
        return len(self.keys)

    def store(self, path):
        path = Path(path)
        key = audio_key(path)
        if key[1] and key in self.keys:
            path.unlink(missing_ok=True)
            return None
        if key[1]:
            for old in self.broken.pop(key, []):
                old.unlink(missing_ok=True)
            self.keys.add(key)
        return move_unique(path, self.root)
