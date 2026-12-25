# Windows test of golem v0.7.7 and the Golem Engine 9.9-g14 — handoff note (2026-12-25)

> **Status: TO RUN.** Written on the Linux dev box for the agent session that opens on the Windows dev box (golem_3,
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

*(to fill in on Windows: one line per check — PASS / FAIL / NOT RUN, with the figures and the exact lines)*
