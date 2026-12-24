import asyncio

from camoucat.async_api import AsyncCamoucat
from camoucat.humanize import raw
from spotify_scraper import AsyncSpotifyClient

from . import config, output
from .arguments import parse_arguments
from .inputs import read_entries
from .library import Library
from .planning import deduplicate_targets, plan_entries
from .repair import plan_repairs
from .runner import run_downloads
from .session import Session
from .spotify_urls import parse_url, target_url
from .startup import StartupProgress, enable_windows_vt
from .storage import load_checkpoint


def print_preview(targets, duplicates_removed):
    counts = {}
    for target in targets:
        kind = parse_url(target_url(target))[0] or "other"
        counts[kind] = counts.get(kind, 0) + 1
    breakdown = ", ".join(f"{count} {kind}" for kind, count in sorted(counts.items())) or "no tasks"
    print(f"Preview: {len(targets)} tasks ({breakdown})")
    print(f"Already downloaded: {sum(isinstance(t, dict) and bool(t.get('already_done')) for t in targets)}")
    print(f"Duplicate tasks removed: {duplicates_removed}")
    print("No downloads started. Run the same command without --preview to start.")


async def build_targets(session, args):
    if args.resume:
        targets = load_checkpoint()
        session.report(f"Restoring {len(targets)} saved tasks", 88)
        return targets, 0
    if args.repair:
        targets = await plan_repairs(session, args.dry_run)
    else:
        if args.query:
            entries, expand_playlists = [args.query], False
        else:
            entries, expand_playlists = read_entries(args.input)
        targets = await plan_entries(session, entries, args.only,
                                     expand_playlists or args.playlist_discography)
    unique = deduplicate_targets(targets)
    return unique, len(targets) - len(unique)


async def main(args):
    startup = StartupProgress()
    startup.update("Preparing music folder", 4)
    config.MUSIC_DIR.mkdir(parents=True, exist_ok=True)
    library = Library()
    indexed = await asyncio.to_thread(library.index)
    startup.update(f"Indexed {indexed} existing tracks", 10)
    startup.update("Launching browser", 18)
    async with AsyncCamoucat(
        headless=not args.show_browser,
        passthrough=True,
        humanize={"keyboard": raw()},
        i_know_what_im_doing=True,
    ) as browser:
        startup.update("Browser ready · creating context", 25)
        context = await browser.new_context(accept_downloads=True)
        spotify = AsyncSpotifyClient()
        session = Session(context, spotify, library, startup)
        try:
            startup.update("Preparing download tasks", 30)
            preserved = []
            if args.repair and not args.dry_run and config.CHECKPOINT_FILE.is_file():
                preserved = load_checkpoint()
            targets, duplicates = await build_targets(session, args)
            startup.finish(f"Ready · {len(targets)} download tasks")
            session.startup = None
            if args.preview:
                print_preview(targets, duplicates)
            elif targets and not args.dry_run:
                await run_downloads(session, targets, args.concurrency, preserved, duplicates)
        finally:
            await context.close()
            await spotify.aclose()


def run(argv=None):
    enable_windows_vt()
    args = parse_arguments(argv)
    output.set_mode(args.mode)
    try:
        asyncio.run(main(args))
    except KeyboardInterrupt:
        print(f"\nInterrupted. Resume saved tasks later with: run --resume "
              f"(checkpoint: {config.CHECKPOINT_FILE.name})")
