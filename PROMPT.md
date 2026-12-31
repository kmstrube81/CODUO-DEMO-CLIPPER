# CoD:UO Demo Clipper

Build a Windows tool that takes a Call of Duty: United Offensive 1.51 demo (`.dm_3`), finds clip-worthy moments, and turns the ones I pick into video files ready for Discord or Instagram. The installed game does the rendering. We never reimplement the engine.

Start by reading `reference/`, then give me a short plan and wait for my OK before writing code. Work one phase at a time and stop at the end of each so I can test in the real game.

## User flow
1. Drop in a demo (or pick one from the demos folder).
2. See a ranked list of moments with checkboxes.
3. Click once. Each selected clip is cut, played, recorded, trimmed and exported without further input.

## What already works
`reference/` is tested Python 3, standard library only:
- `uodemo.py`: decodes `.dm_3` (network protocol 22) into gamestate, server commands and snapshots.
- `uocut.py`: re-encodes messages. Its output matched a real demo byte for byte.
- `cut.py`: `python cut.py in.dm_3 out.dm_3 START END`. Cuts at any time and verifies every snapshot against the source.
- `kills.py`: kills as JSON lines, with the on-screen player and a flag for final-killcam replays.
- `tables.json`: field tables used by the decoder.

I have played demos cut this way in the retail client and they work. Treat this as the known-good baseline. If you restructure or port it, prove the new version produces identical output first.

## Format facts
- Demos hold server snapshots, not inputs. A cut file is: rebuilt gamestate, one full snapshot, the later messages, then two -1 longs.
- Snapshots can be deltas from more than one frame back. Any message whose base is before the cut must be re-sent as a full snapshot, keeping its server commands. `cut.py` does this.
- Kills are `EV_OBITUARY` temp entities (`eType` 225 = 16 + 209). `eventParm` bit 7 set means a means-of-death id, otherwise it is a 1-based index into the weapon list in configstring 7.
- Headshot kills do not carry the weapon. It can only be guessed from what the attacker is holding.
- Server command `n` is a map restart, which is a new round in S&D.
- The final killcam replays obituaries, usually from the killer's view. Leave replays out of stats but offer them as clips.

## Point of view matters most
A demo shows only what the recorder saw: their own view, whoever they spectated, or a killcam. In my sample only 24 of 134 live kills were on the killer's screen, but 13 of 16 killcam replays were. Rank on-screen moments first and label the rest clearly. Then score multikills in a short window, 1vX clutches, unusual kills (headshot, melee, grenade), round-winning kills, and bursts of chat straight after. Keep the weights in a config file.

## Launching the game
```
CoDUOMP.exe +set fs_game <mod> +set r_fullscreen 0 +set logfile 2 +set nextdemo quit +demo <clip>
```
- The client ignores the demo's own `fs_game`, so read it from configstring 1 and pass it at launch. It cannot be set from the in-game console.
- Check that the map and mod are installed before launching, and give a clear message if not.
- `nextdemo quit` should close the game when the clip ends, but a key press during playback clears it. Always have a timeout, and only ever close the process this tool started.
- Do not rely on `exec` with `wait` for timing. It counts frames, not time.
- Never overwrite the source demo or my game config. Clean up temporary clips afterwards. If a launch changes saved settings such as `r_fullscreen`, restore them.

## Recording
- Version 1 captures the game window live. FFmpeg 8.1 added a `gfxcapture` source (Windows Graphics Capture) that can select a window by executable name. It has no audio, so pair it with per-process WASAPI loopback capture and keep the two in sync.
- Do not require OBS.
- Start clips a few seconds early, detect when gameplay actually appears, then trim the loading screen.
- Export presets: 16:9 for Discord with a configurable size limit, and 9:16 for Instagram.
- Later option: `cl_avidemo` for frame-perfect video. It writes one screenshot per frame and has no sound.

## Phases
1. **Core:** package the decoder and cutter with tests, including a byte-identical re-encode test on my sample demo.
2. **Detection:** ranked moments from the command line. I will check the results against what I remember.
3. **Play and record:** one clip, from cut to a trimmed MP4 with sound, unattended.
4. **Export and batch:** presets and several clips in a row, surviving a failed clip.
5. **Interface:** the simple window described above, packaged so other players can run it without installing Python.

## Not yet proven: check, don't assume
- Whether `nextdemo quit` closes the game reliably on a normal Windows install.
- Where `console_mp.log` and the demos folder end up when a mod is loaded.
- Whether window capture and per-process audio work with this 2004 OpenGL game.
- Demos from other mods, maps and gametypes. Only one S&D demo has been tested. The replay rule in `kills.py` assumes one death per round, so it needs changing for respawn modes.
- Client state from before a cut, such as sounds already playing or cvars set by the server, is not carried over.

## Ground rules
- Call of Duty 1 and United Offensive 1.51 only. Never assume CoD2 or later behaviour, commands or cvars. If you are unsure, say so and suggest a quick in-game test.
- No game injection or memory reading.
- Demos come from other people, so treat them as untrusted: bounds-check, fail cleanly, and never pass text from a demo into a shell command.
- Keep decoding, detection, cutting, launching, capture and export as separate modules. Only launch and capture should need Windows.
- Explain key decisions briefly and ask before adding large dependencies.

## Licensing
The field tables came from https://github.com/janost/vcod (GPL-3.0) and the Huffman tree in `tables.json` came from https://github.com/sunspinx/cod-demo-radar (AGPL-3.0). Tell me the options before anything is published. vcod's `docs/research/cod11-demos.md` and `coduo-diff.md` are the best protocol references.
