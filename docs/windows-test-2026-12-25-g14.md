# Windows test of golem v0.7.7 and the Golem Engine 9.9-g14 — handoff note (2026-12-25)

> **Status: RESULTS IN (2026-12-26), except check 9 (not run) and what checks 4 and 6 to 8 say is not measured.** Written on the Linux dev box for the agent session that opens on the Windows dev box (golem_3,
> the same PC in dual boot). The agent runs the checks below with the user, **fills in the "Results" section at the
> end of this file** (and nothing else, unless a fix is needed: then say which commit), and the Linux session reads it
> back. Delete this file once its conclusion is copied into [platforms.md](platforms.md) and
> [golem-fx-sheet.md](golem-fx-sheet.md) §7.

## What changed since the last Windows test (2026-12-19, engine 9.9-g12)

- **Golem Engine 9.9-g14**: one change over g13, in the watcher (`golem/engine/golem_watch.lua`): a `meters` command
  that reads golem-fx meters by name (read-only VST3 parameters) and the route's peak into `presets\.meters.json` at
  10 Hz, armed for up to 10 minutes. g13 (Windows crash fixes on recall) was released on 2026-12-22.
- **golem-fx 0.8.6** (0.8.5 + a descriptor flag): seven new pedals — Dynamic EQ, Leveler, Arpeggiator, Upright, Seq
  Filter, Talkbox, Anti-Feedback. On Linux under REAPER none of them freezes the engine (stall bench, each alone).
  **Never measured on Windows.**
- **ffmpeg 9.1** is now installed on Windows (`native\ffmpeg\bin\ffmpeg.exe`, by the setup and at the restart after
  an update).
- **The rack side** (golem `main` from 51b555f0): Ring out in the Anti-Feedback sheet, the Leveler panel (Learn
  target), the step grid of Arp / Seq Filter / Killswitch, gestures on a footswitch (`foot_gesture`), the `clear`
  pulse after a recall. Under REAPER the meters are read by `golem_apply.lua` `meters_arm` into the runtime file
  `golem-meters.json` (`C.runtime_file`, not `/dev/shm` on Windows); under the Golem Engine from
  `presets\.meters.json`.

## Before you start

1. `git pull` in the golem clone: the engine pin reads **9.9-g14** and golem-fx **0.8.6**
   (`provision\windows\pins.json`).
2. Restart golem (or `provision.desktop setup`): the catch-up installs the engine, golem-fx and ffmpeg. Check
   `%USERPROFILE%\opt\golem-engine` holds g14 (its `VERSION` or the package's notes) and `native\ffmpeg\bin\ffmpeg.exe`
   exists.
3. Nobody plays during checks 2 and 3 (test tone, rebuilds).

## The checks, in this order

| # | What | How | Expected |
|---|---|---|---|
| 1 | Versions in place | Settings ▸ About; `native\ffmpeg\bin\ffmpeg.exe -version` | Golem Engine 9.9-g14, golem-fx 0.8.6, ffmpeg 9.1 |
| 2 | Engine bench | Rack **not** on the Golem Engine (OSC 3819 is shared): `set "PYTHONUTF8=1"& .venv\Scripts\python tools\check-engine-ardour.py --engine-dir %USERPROFILE%\opt\golem-engine --keep`, 5 runs | Ends with `OK`. Known before g14: `écoute : la DI est rendue…` fails on Windows (short render file). Any other `FAIL`, and above all an engine exit code, is a finding: copy the line |
| 3 | Stall bench, the seven pedals, **under REAPER** | Rack on REAPER, a patch loaded. **One pedal per run** (several in one run gave false 600–1200 ms stalls on Linux: a plugin slow to load makes its `fxadd` land late and pollute the next measure): `.venv\Scripts\python tools\check-block-stall.py --track "Sandbox #Input 1" "VST3: GoleM FX Talkbox (GoleM)"`, then Arp, Upright, Seq Filter, Anti-Feedback, Dynamic EQ, Leveler; plus one known-good control (`"VST: ReaEQ (Cockos)"`) | `ok`, a few ms, like the control. A `FIGE` on a pedal alone is a finding: rerun it once alone before reporting |
| 4 | Ring out under REAPER | Designer: add an Anti-Feedback on a vocal or guitar lane, open its sheet, Ring out, raise the monitor until it rings, Stop, Keep | Frequencies appear while it rings; Keep fills the Fixed row; the patch saved and reloaded keeps them. If no frequency ever appears: read the runtime `golem-meters.json` (has it `vals`?) and `presets\.apply.log` (`meters: boucle armée`) |
| 5 | Same under the Golem Engine | Switch the rack to the Golem Engine, same steps | Frequencies appear (from `presets\.meters.json`). Nothing appears = the engine is still g13, or the meter names do not match: copy `presets\.watch.log` lines `meters :` (it says how many named meters it found) |
| 6 | Leveler | A Leveler on a vocal lane, sing (or play) 5 s, Learn target | Ride moves, the light goes Ride while you sing, Target is set to the loudness shown |
| 7 | Step grid | An Arpeggiator, its sheet ▸ More ▸ Steps; figure Custom; play | Columns follow the arp (the lit column), a column dragged changes the note, Gate off silences that step |
| 8 | Gesture on a footswitch (if the pedalboard is plugged) | MIDI assign tab of the Arpeggiator: put it on switch 7, choose Hold | Each press toggles Hold (the chip sends no release on stomps): the arp freezes, the next press frees it. From /live, a tap does the same |
| 9 | A golem.fm upload that needs ffmpeg | A take uploaded to golem.fm (or a patch preview job) | No `no_ffmpeg` in the bridge log |
| 10 | UI | `.venv\Scripts\python tools\check-ui.py --test-content` | As on Linux (55 pages; the Wi-Fi page may show the local network's name) |

## If something fails

- **A pedal freezes REAPER on Windows (check 3)**: quarantine it as data for Windows only (`effects-windows.json`),
  never in the shared catalogue, and say it to the Linux session with the figures.
- **The engine dies (check 2 or 5)**: copy the exit code, the section and `engine.log` (`--keep`), do not retry
  blindly. The fall back is `tools/bump.py golem-engine 9.9-g13 --system windows`.
- **No meters under the Golem Engine but the log says 0 named meters**: VST3 read-only parameters may not reach
  Ardour's Windows host as output parameters; say it — the fix is in golem-engine.

## Results

Run 2026-12-26 on the Windows dev box by the agent, after `git pull` (98e9c4b8) and `provision.desktop setup` (from
engine 9.9-g12: this box never had the released g13). Check 9 was not run; 4 and 6 to 8 are only partly evidenced.

| # | Result | Detail |
|---|---|---|
| 1 | PASS | The bridge reports engine `9.9-g14`, pinned `9.9-g14`; the setup installed golem-fx 0.8.6 (65 plugins, the seven new ones present); `ffmpeg -version`: `n9.1-58-gdc3fa0e87b-20261224`. The About page itself was not looked at |
| 2 | FAIL (5 runs), **no engine crash** | `écoute : la DI est rendue…` 5/5 (2.16–2.19 s, the known short render). `prise : un rappel PENDANT la prise ne la coupe pas` 3/5 (2.99 s for a threshold of 3.0; passing runs 3.02 and 3.05). `backing : saut de section vers l'arrière` 3/5 (32.76–32.77 s for a threshold of 33.0; passing runs 33.01). `looper : décompte d'une mesure…` 1/5 (`tôt None`, len 2). **g12 against g14**, alternated, `--only rig,rec,backing`, 4 runs each: all pass on both, same figures (take 3.05–3.09 s on g12, 3.06–3.08 s on g14; jump 33.00–33.02 s on both). So no sign of a g14 regression on these two: the thresholds sit within 0.1 s of the normal value. Why the full bench falls just below them more often is not established. Side finding: `--only rec` without `rig` dies on a missing `reaper\FXChains` folder |
| 3 | PASS | Under REAPER, AudioBox iTwo, patch Jazz Box, track `Sandbox #Input 1`, one pedal per run, 8 switch-ons each. Worst value: Talkbox 3 ms, Arp 2, Upright 4, Seq Filter 3, Anti-Feedback 3, Dynamic EQ 4, Leveler 3; ReaEQ 2 ms before and 3 ms after. REAPER stayed up, probes removed |
| 4 | PARTIAL | First try: the block went live under REAPER but Ring out was not started. After the fix of check 5, on the guitar lane of Eight String: `/api/gfx/ringout` returns all 26 meters by id, every one at 0 (quiet input, 4 s). **Not measured under REAPER**: a notch actually found (REAPER reads the displayed text, so a frequency shown in kHz would come out wrong), Keep, save and reload. Finding: the catalogue offered the block on voice lanes only, while check 4 says "vocal or guitar lane" and the factory preset `acoustic-fixed-only` is for guitar; `guitar` added to its roles in `effects.json` (uncommitted) |
| 5 | **FAIL, then PASS with a bridge fix** | Golem Engine 9.9-g14, patch Eight String with an Anti-Feedback on the guitar lane. `POST /api/gfx/ringout` answers ok, `presets\.meters.json` is written with `vals: {}`; `presets\.watch.log`: `meters : bloc feedback-suppressor-nmyr, 0 meter(s) nommé(s)`. **Not the engine, and nothing in the cause is specific to Windows**: the VST3 host only knows a parameter's title (`Live 1 Freq`), the bridge asked for the golem-fx id (`live1_hz`). The same command sent with the titles, same live block: `26 meter(s) nommé(s)`, `Live 1 Freq 708.8, Live 1 Kind 4, Live 1 Cut 3`. So the g14 `meters` command works. Leveler and step grid had the same fault (titles `Ride`, `Voice Loudness`, `Voice`, `Step`, read in an isolated engine). Fix, uncommitted: `golem_fx.meter_titles`, ids translated both ways in `routes_dev.py`, one test. After a restart with the fix, the maintainer ran Ring out from the sheet (`presets\.watch.log` 10:50:52, 26 meters found) and reported it good. `golem_apply.lua` compares with the parameter name too: same fault, same fix, see check 4 |
| 6–8 | Reported good by the maintainer, no trace | They answered "all good" for the four UI checks together. The engine log shows no `meters` line for a Leveler or an Arpeggiator after the restart, although opening either sheet arms one, and neither block is in the patch: no figure to give. The titles of their meters were checked in an isolated engine (check 5) |
| 9 | NOT RUN | The maintainer makes no recording in this session |
| 10 | FAIL, inventory only | All 55 pages render (console, scroll, French, brand). `inventory — controls gone`, 8: four on `#/system/sys/display` (that page was redesigned in c571ffb0; `tests/ui/inventory-win32.json` still lists the old controls), two on `#/system/connect/wifi` (names of local networks), two on `#/library/samples/short` (`→ Songs`, `🗑`: cause not checked). The 110 new ones are nearly all the `⚠ No sound card` banner and its `Use AudioBox ASIO Driver` button. Inventory not updated |
