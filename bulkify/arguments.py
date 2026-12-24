import argparse
from pathlib import Path

from . import config, output


def parse_arguments(argv=None):
    parser = argparse.ArgumentParser(
        prog="bulkify",
        description="Download Spotify tracks, albums, playlists, or artist discographies.",
    )
    parser.add_argument("-i", "--input", type=Path,
                        help="text file with one Spotify URL or search name per line (default: downloads.txt)")
    parser.add_argument("queries", nargs="*", help="Spotify URL or search name (quote multiword names)")
    parser.add_argument("-c", "--concurrency", type=int, default=config.CONCURRENCY,
                        help=f"maximum simultaneous downloads (default: {config.CONCURRENCY})")
    parser.add_argument("--show-browser", action="store_true", help="show the Camoucat browser window")
    parser.add_argument("--resume", action="store_true", help="resume unfinished tasks from the checkpoint")
    parser.add_argument("--preview", action="store_true", help="summarize the task list without downloading")
    parser.add_argument("--only", choices=("all", "albums", "tracks"), default="all",
                        help="keep only album or track tasks")
    parser.add_argument("--playlist-discography", action="store_true",
                        help="expand playlist artists to their discographies")
    parser.add_argument("--repair", action="store_true",
                        help="rename files, delete truncated tracks and download them again")
    parser.add_argument("--dry-run", action="store_true", help="with --repair, only report what would change")
    parser.add_argument("--mode", choices=output.MODES, default=output.NORMAL,
                        help="amount of information shown (default: normal)")
    args = parser.parse_args(argv)
    if args.queries and args.input:
        parser.error("use either a direct query or --input, not both")
    if args.resume and (args.queries or args.input or args.preview):
        parser.error("--resume cannot be combined with a query, --input, or --preview")
    if args.repair and (args.queries or args.input or args.preview or args.resume):
        parser.error("--repair cannot be combined with a query, --input, --preview, or --resume")
    if args.dry_run and not args.repair:
        parser.error("--dry-run requires --repair")
    args.query = " ".join(args.queries).strip() or None
    args.input = (args.input or config.LINKS_FILE).resolve()
    if args.concurrency < 1:
        parser.error("--concurrency must be at least 1")
    if args.resume and not config.CHECKPOINT_FILE.is_file():
        parser.error(f"no saved tasks found in {config.CHECKPOINT_FILE.name}")
    return args
