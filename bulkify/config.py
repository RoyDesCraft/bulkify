from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SITE_URL = "https://spotidownloader.com/en20"
DEFAULT_LINKS = [
    "https://open.spotify.com/intl-en/artist/56ZTgzPBDge0OvCGgMO3OY",
]
LINKS_FILE = ROOT / "downloads.txt"
MUSIC_DIR = Path(r"C:\Users\legof\OneDrive\Documents\music")
ERROR_LOG = ROOT / "download_errors.log"
FAILED_DOWNLOADS = ROOT / "failed_downloads.txt"
CHECKPOINT_FILE = ROOT / "download_checkpoint.json"
DIAGNOSTICS_DIR = ROOT / "download_diagnostics"

CONCURRENCY = 5
ATTEMPTS = 2
DELETE_ZIP = True
AUDIO_EXTENSIONS = {".mp3", ".flac", ".m4a", ".ogg", ".opus", ".wav", ".aac", ".wma"}
SITE_PREFIX = "SpotiDownloader.com - "

TRUNCATED_MIN_SECONDS = 29.0
TRUNCATED_MAX_SECONDS = 30.5
DURATION_TOLERANCE_SECONDS = 3.0

CONVERSION_TIMEOUT = 1_800_000
RESULT_TIMEOUT = 180_000
DOWNLOAD_EVENT_TIMEOUT = 300_000
DOWNLOAD_MANAGER_TIMEOUT = 900_000
FINAL_CLICK_TIMEOUT = 900_000
MIN_TRACK_DOWNLOAD_DISPLAY = 0.8
METADATA_CONCURRENCY = 6
