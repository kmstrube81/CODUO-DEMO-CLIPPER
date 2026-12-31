# CoD:UO Demo Clipper

Finds the best moments in Call of Duty: United Offensive 1.51 demos (`.dm_3`), cuts them into
short demos, and records them as MP4 videos using your installed game. See `PROMPT.md` for what
is planned.

    python -m uoclip moments game.dm_3
    python -m uoclip moments game.dm_3 --cut 1,3
    python -m uoclip record game.dm_3 --pick 1
    python -m uoclip info game.dm_3
    python -m uoclip cut game.dm_3 clip.dm_3 1:35 2:05 --map 2

Times count from the start of the chosen map. A demo can hold several maps; a clip never
crosses from one to the next. Every clip is checked against its source before it is saved,
and the source is never changed.

## Moments

Moments seen through the player's eyes, live or in the killcam, rank above the rest. `--all`
adds those nobody was watching, `--recorder` keeps only the recording player's, and
`--player NAME` picks one player. Only Search and Destroy is supported so far.

To change the scoring, run `python -m uoclip config` and edit the `uoclip.toml` it writes.

## Recording

Recording needs Windows 10 build 20348 or later (any Windows 11), the demo's map and mod
installed, and FFmpeg 8.1 or later in `tools/ffmpeg`, on the PATH or given with `--ffmpeg`.

The game opens in the background with keyboard and mouse input blocked, plays the clip and
closes. You can keep using the PC, but its picture must fit your desktop. The default is the
largest size that does, up to 1080 lines: 4:3 on a 4:3 desktop, otherwise 16:9. `--size 1024x576`
picks another.

The game runs with a temporary home folder, so your config, demos and screenshots are not
touched. Only one copy of the game can run at a time.

## Tests

    python -m unittest discover tests       # seconds, needs no demos
    python tests/full_check.py              # minutes, compares with reference/ on your demos

## Licence

AGPL-3.0-or-later. See `LICENSE`, and `NOTICE.md` for data from other projects.
