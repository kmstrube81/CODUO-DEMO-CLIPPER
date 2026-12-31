# UO Demo Clipper

Turns Call of Duty: United Offensive 1.51 demos (`.dm_3`) into videos for Discord and Instagram.
It finds the best moments, plays them in your installed game in the background and records them.

## Using it

1. Unpack the zip anywhere and run `UO Demo Clipper.exe`. Windows may warn that the publisher
   is unknown, because the program is not signed.
2. Pick a demo from the list, or drop one on the window.
3. Tick moments under **Best moments**, or make your own clips under **Manual**.
4. Press **Preview** to watch the chosen clips full screen in the game. They play one
   after another; Space skips one and Esc stops. Nothing is recorded.
5. Check the output folder, choose which versions to make and press **Record**. The full quality
   original is always made.

Under **Manual**, every round start, round end and kill is listed. Set one as the start and
another as the end. Round starts and ends are exact. A clip starting on a kill begins 5 seconds
before it, and one ending on a kill stops 3 seconds after. A round ends just before the next one
starts, so its killcam is included. A clip can't cross from one map to another.

To adjust one of the best moments, tick it and open **Manual**: its first and last kills are
already marked. With several ticked, the earliest one is marked. Once you change the marks or add
the clip, all best moments are unticked, so only your own clips are recorded.

You need Windows 11, the game, and the demo's map and mod. (Windows 10 mostly can't record one
program's sound.) Nothing else has to be installed.

## Command line

`uoclip.exe` does the same without the window. From source, use `python -m uoclip`.

    uoclip moments game.dm_3
    uoclip moments game.dm_3 --cut 1,3
    uoclip preview game.dm_3 --pick 1,3
    uoclip record game.dm_3 --pick 1,3 --preset discord,instagram
    uoclip events game.dm_3
    uoclip record game.dm_3 --from 11 --to 14
    uoclip info game.dm_3
    uoclip cut game.dm_3 clip.dm_3 1:35 2:05 --map 2

Times count from the start of the chosen map. Every clip is checked against its source before it
is saved, and the source is never changed.

## Moments

Moments seen through the player's eyes, live or in the killcam, rank above the rest. `--all`
adds those nobody was watching, `--recorder` keeps only the recording player's, and
`--player NAME` picks one player. Only Search and Destroy is supported so far.

To change the scoring, run `uoclip config` and edit the `uoclip.toml` it writes.

## Recording

The game opens in the background with keyboard and mouse input blocked, plays the clip and
closes. You can keep using the PC, but its picture must fit your desktop. The default is the
largest size that does, up to 1080 lines: 4:3 on a 4:3 desktop, otherwise 16:9. `--size 1024x576`
picks another.

Each moment is kept at full quality in the output folder (`videos` on the command line), named after its place in the demo, plus one
file per preset:

- `discord`: the same picture, never over a size limit (20 MB unless you change it).
- `instagram`: vertical, with the whole picture over a blurred background.
- `instagram-crop`: vertical, zoomed to fill the screen, with the kill feed on top.

A clip that fails is tried once more and then skipped. Running the same command again makes only
what is missing; `--force` redoes everything. The size limit, Instagram frame
rate and kill feed position are in the `[export]` part of `uoclip.toml`, or in the window's Settings.

The game runs with a temporary home folder, so your config, demos and screenshots are not
touched. Only one copy of the game can run at a time. The PC is kept awake until
the videos are finished.

## Building

See `BUILDING.md`.

## Licence

AGPL-3.0-or-later. See `LICENSE`, and `NOTICE.md` for data from other projects.
