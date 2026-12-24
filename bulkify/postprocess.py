import shutil
import tempfile
import zipfile
from pathlib import Path

from . import config
from .catalog import find_album
from .integrity import TruncatedTrackError, is_suspect, is_truncated
from .library import move_unique, rename_from_title, unique_path
from .metadata import fetch_duration, needs_album
from .tags import audio_duration, read_audio_info, write_metadata
from .text import music_key, sanitize, track_label


def match_metadata(artist, title, path, index):
    titles = [title, Path(path).stem]
    for value in tuple(titles):
        if " - " in str(value or ""):
            titles.extend(str(value).split(" - ", 1))
    artist_key = music_key(artist)
    for name in dict.fromkeys(music_key(t) for t in titles if t):
        candidates = index.get(name, [])
        if len(candidates) == 1:
            return candidates[0]
        exact = [
            m for m in candidates
            if artist_key and (
                artist_key in music_key(m.get("artist"))
                or music_key(m.get("artist")) in artist_key
            )
        ]
        if len(exact) == 1:
            return exact[0]
    return None


async def check_integrity(session, path, metadata, spotify_id):
    if not is_suspect(path):
        return
    expected = metadata.get("duration") or await fetch_duration(session, metadata.get("spotify_id") or spotify_id)
    if is_truncated(path, expected):
        name = metadata.get("title") or Path(path).stem
        raise TruncatedTrackError(f"Truncated track ({audio_duration(path):.1f}s): {name}")


async def enrich_metadata(session, path, metadata, progress, task_id, spotify_id=None):
    file_artist, file_album, file_title = read_audio_info(path)
    result = dict(metadata or {})
    result["title"] = result.get("title") or file_title
    result["artist"] = result.get("artist") or file_artist
    title = str(result.get("title") or "").strip()
    name = title or Path(path).stem
    if progress.tasks.get(task_id, {}).get("type") == "Track":
        label = track_label(result.get("artist"), name, result.get("album") or file_album)
        progress.update(current=label, task_id=task_id)
    else:
        progress.update(detail=name, task_id=task_id)
    if needs_album(result) and file_album and music_key(file_album) != music_key(title):
        result["album"] = file_album
        result.setdefault("albumartist", file_artist)
    if needs_album(result):
        progress.update(phase="Searching metadata", task_id=task_id)
        fallback = await find_album(session, result, result.get("spotify_id") or spotify_id)
        if fallback:
            result.update(fallback)
    return result, bool(result.get("album") and not needs_album(result))


def extract_safely(archive, destination):
    destination = Path(destination)
    root = destination.resolve()
    for info in archive.infolist():
        relative = Path(info.filename.replace("\\", "/"))
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError(f"Unsafe path in ZIP archive: {info.filename}")
        if (info.external_attr >> 16) & 0o170000 == 0o120000:
            raise ValueError(f"Symbolic link rejected in ZIP archive: {info.filename}")
        parts = [part.strip() for part in relative.parts]
        if not parts or any(part in {"", ".", ".."} for part in parts):
            raise ValueError(f"Unsafe path in ZIP archive: {info.filename}")
        target = (destination / Path(*parts)).resolve()
        if target != root and root not in target.parents:
            raise ValueError(f"Unsafe path in ZIP archive: {info.filename}")
        info.filename = "/".join(parts) + ("/" if info.is_dir() else "")
        target.parent.mkdir(parents=True, exist_ok=True)
        archive.extract(info, destination)


async def process_zip(session, zip_path, index, album_meta, progress, task_id):
    truncated = []
    with tempfile.TemporaryDirectory(dir=session.library.root) as temporary:
        temporary = Path(temporary)
        with zipfile.ZipFile(zip_path) as archive:
            extract_safely(archive, temporary)
        for path in temporary.rglob("*"):
            if not path.is_file():
                continue
            if path.suffix.lower() not in config.AUDIO_EXTENSIONS:
                move_unique(path, session.library.root)
                continue
            artist, _, title = read_audio_info(path)
            metadata = dict(match_metadata(artist, title, path, index or {}) or {})
            for key, value in (album_meta or {}).items():
                if metadata.get(key) in (None, "") and value:
                    metadata[key] = value
            try:
                await check_integrity(session, path, {**metadata, "title": metadata.get("title") or title}, None)
            except TruncatedTrackError as error:
                truncated.append(str(error))
                continue
            metadata, album_found = await enrich_metadata(
                session, path, metadata, progress, task_id, metadata.get("spotify_id")
            )
            progress.update(phase="Finalizing", task_id=task_id)
            if album_found:
                write_metadata(path, metadata, remove_missing=True)
            session.library.store(rename_from_title(path, metadata.get("title") or title))
    if config.DELETE_ZIP:
        Path(zip_path).unlink(missing_ok=True)
    if truncated:
        raise TruncatedTrackError(f"{len(truncated)} truncated track(s): {'; '.join(truncated)}")


def clean_stem(path, artist):
    stem = path.stem
    if not stem.casefold().startswith(config.SITE_PREFIX.casefold()):
        return stem
    stem = stem[len(config.SITE_PREFIX):].strip()
    suffix = f" - {artist}" if artist else ""
    if suffix and stem.casefold().endswith(suffix.casefold()):
        return stem[:-len(suffix)].strip()
    return stem.rsplit(" - ", 1)[0].strip() if " - " in stem else stem


async def process_file(session, path, spotify_id, progress, task_id, seed=None):
    path = Path(path)
    await check_integrity(session, path, seed or {}, spotify_id)
    metadata, album_found = await enrich_metadata(session, path, seed or {}, progress, task_id, spotify_id)
    progress.update(phase="Finalizing", task_id=task_id)
    if album_found:
        write_metadata(path, metadata, remove_missing=True)
    title = metadata.get("title") or read_audio_info(path)[2]
    if title:
        path = rename_from_title(path, title)
    else:
        stem = clean_stem(path, str(metadata.get("artist") or "").strip())
        if stem and stem != path.stem:
            target = unique_path(path.with_name(f"{sanitize(stem)}{path.suffix}"))
            path = Path(shutil.move(str(path), str(target)))
    session.library.store(path)
