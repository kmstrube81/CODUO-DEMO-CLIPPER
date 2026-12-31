# CoD:UO Demo Clipper

Cuts clips out of Call of Duty: United Offensive 1.51 demos (`.dm_3`). Finding moments,
recording and exporting are planned; see `PROMPT.md`.

    python -m uoclip info game.dm_3
    python -m uoclip cut game.dm_3 clip.dm_3 1:35 2:05 --map 2

Times count from the start of the chosen map. A demo can hold several maps; a clip never
crosses from one to the next. Every clip is checked against its source before it is saved,
and the source is never changed.

## Tests

    python -m unittest discover tests       # seconds, needs no demos
    python tests/full_check.py              # minutes, compares with reference/ on your demos

## Licence

AGPL-3.0-or-later. See `LICENSE`, and `NOTICE.md` for data from other projects.
