import re

from . import output
from . import config

SETTING = "PLAYLIST_DISCOGRAPHY_MODE"
SETTING_PATTERN = re.compile(r"(?:PLAYLIST_DISCOGRAPHY_MODE|MODE_DISCOGRAPHIE_PLAYLIST)\s*=\s*(\S*)", re.I)


def read_entries(path):
    expand_playlists = False
    if not path.exists():
        return list(config.DEFAULT_LINKS), expand_playlists
    entries = []
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        setting = SETTING_PATTERN.fullmatch(line)
        if not setting:
            entries.append(line)
        elif setting.group(1).lower() in {"true", "false"}:
            expand_playlists = setting.group(1).lower() == "true"
        else:
            output.show(f"[WARN] Invalid {SETTING} value: {line}")
    return entries, expand_playlists
