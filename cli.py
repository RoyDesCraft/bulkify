import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

HELP = """run [URL or search name] [--preview] [--only all|albums|tracks]
run --input FILE [--concurrency N] [--show-browser] [--playlist-discography]
run --resume
repair [--dry-run] [--concurrency N] [--show-browser]
While running: type cancel <row number> to leave one task queued.
mode minimal|normal|full
exit"""


def tokenize(command):
    parts = shlex.split(command, posix=False)
    return [part[1:-1] if len(part) >= 2 and part[0] == part[-1] and part[0] in "\"'" else part
            for part in parts]


def build_arguments(parts):
    command = parts[0].casefold()
    if command == "run":
        return parts[1:]
    if command == "repair":
        return ["--repair", *parts[1:]]
    return parts if command.startswith("-") else None


MODES = ("minimal", "normal", "full")


def main():
    mode = "normal"
    print("Bulkify CLI")
    print("Commands: run [options], repair [options], mode, help, exit")
    print('Examples: run --input downloads.txt --concurrency 3, run "artist:Beach House", repair --dry-run')
    while True:
        try:
            line = input("bulkify> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if not line:
            continue
        if line.casefold() in {"exit", "quit"}:
            return
        if line.casefold() in {"help", "?"}:
            print(HELP)
            continue
        words = line.casefold().split()
        if words[0] == "mode":
            if len(words) == 2 and words[1] in MODES:
                mode = words[1]
            print(f"Display mode: {mode} (available: {', '.join(MODES)})")
            continue
        try:
            arguments = build_arguments(tokenize(line))
        except ValueError as exc:
            print(f"Invalid command: {exc}")
            continue
        if arguments is None:
            print("Unknown command. Type help for available commands.")
            continue
        try:
            subprocess.run([sys.executable, "-m", "bulkify", "--mode", mode, *arguments], cwd=ROOT, check=False)
        except KeyboardInterrupt:
            print()


if __name__ == "__main__":
    main()
