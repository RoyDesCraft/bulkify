# Spotify downloader CLI

Run `run.bat` from this folder or double-click it to open the command prompt.
It waits for a command before starting a download.

Available commands:

```text
run
run --input downloads.txt --concurrency 3
run --preview --input downloads.txt
run --only tracks "artist:Beach House"
run --only albums "https://open.spotify.com/playlist/..."
run "track:Space Song"
run --playlist-discography "https://open.spotify.com/playlist/..."
run --input failed_downloads.txt
run --resume
run --show-browser
help
exit
```

The default input file is `downloads.txt`. Put one Spotify URL or search name
on each line. Entries can use `artist:`, `album:`, `track:`, or `playlist:`
prefixes. `MODE_DISCOGRAPHIE_PLAYLIST=true` makes playlist inputs expand to
the discographies of their artists.

Failed Spotify URLs are saved in `failed_downloads.txt` for retry. Successful
URLs that were previously listed there are removed after the next run.

Artist discographies download each album that has missing tracks as a whole;
tracks already in the music folder are discarded during sorting. Use
`--only tracks` to download missing tracks individually instead.

Press Ctrl+C during a download to stop it and keep unfinished tasks in
`download_checkpoint.json`. Start `run --resume` later to continue that queue.
During a run, type `cancel N` using the `#N` shown on a task row to leave that
task queued while the rest continue.
