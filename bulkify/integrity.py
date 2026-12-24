from . import config
from .tags import audio_duration


class TruncatedTrackError(RuntimeError):
    pass


def is_suspect_duration(duration):
    return duration is not None and config.TRUNCATED_MIN_SECONDS <= duration <= config.TRUNCATED_MAX_SECONDS


def is_suspect(path):
    return is_suspect_duration(audio_duration(path))


def is_truncated(path, expected=None):
    duration = audio_duration(path)
    if not is_suspect_duration(duration):
        return False
    return expected is None or expected - duration > config.DURATION_TOLERANCE_SECONDS
