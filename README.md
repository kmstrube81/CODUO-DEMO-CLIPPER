# CoD:UO Demo Clipper

Finds the best moments in Call of Duty: United Offensive 1.51 demos (`.dm_3`) and cuts them
into short demos. Recording and exporting video are planned; see `PROMPT.md`.

    python -m uoclip moments game.dm_3
    python -m uoclip moments game.dm_3 --cut 1,3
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

## Tests

    python -m unittest discover tests       # seconds, needs no demos
    python tests/full_check.py              # minutes, compares with reference/ on your demos

## Licence

AGPL-3.0-or-later. See `LICENSE`, and `NOTICE.md` for data from other projects.
