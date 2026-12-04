# Windows live test — handoff note (2026-11-23)

> **Status: RUN 2026-12-04 on the Windows dev box (results at the end): checks 1, 2, 3 (warm and cold), 4, 6 ✓, heard ✓ (sound through the AudioBox, a take, the looper, the foot controller) — three bugs fixed on the way.** Was: written on the Linux dev box for the agent session that opens on the Windows dev box. It says
> what was found, what is already fixed and pushed, and what has to be checked on real hardware. Delete this file once
> the test is done and its results are in the docs it points to.

## Where this comes from

On 2026-11-23 the README's install lines were run in two bare VMs (Ubuntu 24.04, Windows 11), on release v0.7.1, with
the Golem Engine as the default engine. Linux had no blocking bug. Windows had several; they are fixed in
`e7367017` (golem, `main`) and `1a1827be12` (golem-engine, `main`). **None of this is in a release yet**: v0.7.1 is
still what the install line puts on a machine. The VMs had no sound card: nothing below was heard.

## First, on the Windows box

```
cd <golem>          && git pull
cd %USERPROFILE%\golem-engine && git pull
```

The dev tree `~/golem-engine` wins over the installed package `~/opt/golem-engine` (`provision/golem_engine.py`,
`engine_dir`). Check which one runs before concluding anything: `python provision\golem_engine.py --check`. If golem
runs the **package** (9.9-g4), fix 3 below is not there — the watcher fix lives in the fork, not in the published
package.

## What to check, in this order

| # | What was wrong in the VM | Fix | How to check on the Windows box |
|---|---|---|---|
| 1 | The Golem Engine opened a black console window (`ardour9-lua.exe`) over golem, and `%TEMP%\golem-engine.log` stayed empty | `bridge/engine/ardour.py`: `run.py` gets a hidden console, under `python.exe` | Start golem from the desktop shortcut: no console window; the log grows. Then Settings ▸ Engines, switch away and back: still no window |
| 2 | "Open golem" left the installer window open and frozen behind golem | `installer/platform_windows.py`: `close_app` also closes every browser carrying the installer's profile | Only visible in a full install. Dry run: `set GOLEM_INSTALLER_DRY=1` then `python installer\server.py --open`, go to Done, "Open golem": the window must close |
| 3 | **Engine crash** when a preset with the piano was followed by another within seconds, disk cache cold (`0xC0000005` in `sfizz.dll`, or `0xC0000374`) — 3 cold runs out of 3 | golem-engine `golem/engine/golem_watch.lua`: a removed sampler is kept 60 s (`GRAVE`) before it is destroyed | **The one that matters most.** Reboot Windows, start golem, recall "Jazz Club", then another preset within 4 s. Repeat with "Pop Rock". The engine must not restart: no `restart (crash)` line in `%TEMP%\golem-engine.log`, no "Application Error" for `ardour9-lua.exe` in the Windows Event Viewer |
| 4 | Switching from the Golem Engine to REAPER failed on a PC with no ASIO driver ("Choose an installed ASIO driver") | `bridge/engine/reaper.py`: REAPER starts without a card, as `golem desktop` starts it | On the dev box (it has an ASIO driver) the usual path runs, not the new one: check that the switch to REAPER and back still works and remounts the preset |
| 5 | The Windows install line checked no signature | `provision/bootstrap.ps1`, `Verify-Release` | Already checked in the VM against the published script (v0.7.1 verified, 2323 files; v0.6.4, signed by the old key, refused). Nothing to do unless the install line is rerun |
| 6 | Health proposed "Resync REAPER" for a Golem Engine | `bridge/fixes.py`: the texts name the active engine | Settings ▸ System ▸ Health, or `python tools\doctor.py --list`, with the Golem Engine chosen: no "REAPER" in the labels |

Also worth a look while there, never tested in a VM: **the sound** (the dummy card played nothing), the ASIO card
picked by the Golem Engine at start, a take, the looper.

## If check 3 fails

Read the last 40 lines of `%TEMP%\golem-engine.log` before the `exited with code` line, and the faulting module in the
Event Viewer. What was tried and ruled out: keeping one idle sfizz instance alive so that `sfizz.dll` never unloads —
the crash then moved inside `sfizz.dll` itself. The measured facts are in `docs/ardour-plan.md` §7e ("Fresh Windows 11
VM, 2026-11-23"). The delay is `GRAVE.secs` (60 s); the piano's cold load took up to 13 s in the VM.

## What is left after the test

1. **A new Windows engine package** (9.9-g5) carrying the watcher fix: built on this box like 9.9-g4 (`golem/tools/
   win-build.sh`, `bundle.py`, `docs/ardour-plan.md` §7e), published on Goldoralf/golem-binaries, then pinned in
   `provision/windows/pins.json` (`golem_engine`: version, url, sha256). Until then a machine installed by the install
   line still crashes on check 3. Linux keeps 9.9-g3, whose watcher is older: the same fix reaches it with its next
   package.
2. **A golem release (v0.7.2)** so that the install line and the Update button deliver fixes 1, 2, 4 and 6
   (`tools/release.sh`, from the Linux box where the release key is).
3. **Not done, by choice**: REAPER is still always installed on Windows, even when the Golem Engine is chosen
   (`docs/install-v2.md`, lot 3 — an installer lot, not a bug). A Windows without `ssh-keygen.exe` installs without the
   signature check, and says so (`docs/release-signing.md`): stopping there instead is a one-line decision.

## Reminders that cost time in the VM

- `set PYTHONUTF8=1 & python …` in `cmd` sets the value to `1 ` (with the space) and Python refuses to start: write
  `set "PYTHONUTF8=1"& python …`.
- A file of the engine package has CRLF line endings; the fork has LF. Compare with that in mind.
- `golem_watch.lua` is at Lua's limit of 200 local variables in its main chunk: a new file-level `local` breaks the
  engine at start (`too many local variables`). Use a global table, as `GRAVE` and the MIDI clock do.

## Results (Windows dev box, 2026-12-04)

golem `main` after `f379ebef`, Golem Engine **9.9-g10** (the installed package, `~/opt/golem-engine`; no dev tree
`~/golem-engine` on this box) — it carries the watcher fix of check 3 (`GRAVE` in `golem_watch.lua`). Sound card:
AudioBox ASIO, 512 at 48 kHz. Fixes 1–6 are in releases since v0.7.2; what follows checks them on this machine.

| # | Result |
|---|---|
| 1 | ✓ No visible window for `ardour9-lua` (nor any console) after a desktop start and after a switch REAPER → Golem Engine. The log grows in `%TEMP%\golem-engine.log` — **after a fix** (below): it had moved to `D:\tmp`. |
| 2 | ✓ Dry run (`GOLEM_INSTALLER_DRY=1`, `installer\server.py --open`): `/api/finish` — what "Open golem" calls — closed the installer window (no browser left with `installer-browser` profile) and its server; the golem window stayed. Driven through the API, not a click. |
| 3 | ✓ **Warm and cold.** Jazz Club → Pop Rock 3 s later → Jazz Club → Funk Rock 3 s later, then Pop Rock → Texas Blues 4 s later: no `restart (crash)`, engine PID unchanged, rig-check green. Cold: the same sequence 4 min after a Windows reboot (boot 15:14, recalls from 15:19, no preset recalled before) — crash restarts 4 → 4, PID 28064 unchanged, no Application Error for `ardour9-lua.exe` in the Event Viewer since boot. |
| 4 | ✓ Golem Engine → REAPER in 30 s (Jazz Box remounted, REAPER hidden), REAPER → Golem Engine in 14 s (remounted, rig-check 1/1). On this box the ASIO path runs, not the no-card one. |
| 5 | Not rerun (nothing to do, per the table). |
| 6 | ✓ `tools/doctor.py --list` with the Golem Engine: "Resync Golem Engine", "Restart Golem Engine", "Ask Golem Engine to…" — no REAPER. Nit: "Free the sound card" (PipeWire, Linux only) is listed on Windows. |

Two bugs found on the way, fixed in the commit that adds these results:

- **Every golem start restarted the engine for "audio-dead" ~30 s later** (engine log: `restart (desktop start)` then
  `restart (audio-dead)`, at every start since at least 11-29). The launcher (`provision/desktop.py`) starts the engine
  with its own `ArdourEngine`; the bridge's stayed at `launched_at = 0`, so the "an engine is starting" guard
  (`monitors._engine_settling`, made for the iTwo on 11-25) never applied at start: the slow first seconds were taken
  for a dead stream → card reopened → engine restarted. `ArdourEngine.launched_at` now also reads the date of
  `presets/.engine.pid`, written by `run.py` at every launch, whoever launched it. After the fix: start done in 35 s,
  no reopen, no restart.
- **The engine log went to `D:\tmp\golem-engine.log`.** `RUN_LOG` took `/tmp` when `os.path.isdir("/tmp")` — on Windows
  that is `\tmp` at the root of the current drive, and audio-separator creates `\tmp\audio-separator-models` there
  (its default models folder, even for `--list_models`, which ignores `--model_file_dir`). Since the separation test
  of 2026-12-04 08:25, `%TEMP%\golem-engine.log` no longer grew. Fix: `/tmp` only outside Windows. The `D:\tmp` folder
  left by that test is to delete by hand.

A third bug, seen at the cold start:

- **The foot controller stayed silent after a sound-card change.** `config/midi-ports.json` still said `Volt 276`
  (DIN in and out) while the AudioBox iTwo was plugged: the Volt → iTwo switch happened on 11-29 at 15:22, before the
  switch made the DIN ports follow the card (`desktop_midi.follow_card`, 16:57). Since the configured card was present,
  nothing ran `follow_card` again — "port FCB introuvable" at every start. Fix: the foot reader's thread
  (`FootReader._din_follow_card`) calls `follow_card` when a DIN pedalboard's port is missing, at most every 30 s.
  After the fix: `prises DIN : in Volt 276 -> AudioBox iTwo MIDI In, out Volt 276 -> AudioBox iTwo MIDI Out`, then
  `connecté au FCB (AudioBox iTwo MIDI In 0)`.

Heard, with the musician (2026-12-04): ✓ the sound through the AudioBox ASIO, a take, the looper, and the foot
controller on the iTwo's MIDI IN after the fix above.
