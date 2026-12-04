# Windows test of `golem-setup.exe` — handoff note (2026-12-01)

> **Status: RUN 2026-12-01 in a VM (results at the end) — the file works; the first start on Windows was broken, FIXED
> the same day (see "The fix" at the end), verified in a fresh VM from the working tree, not yet from a release. Round 2 on the Windows dev box 2026-12-04: Edge download and the Windows signature command ✓.** Was: written on the Linux dev box for the agent session that opens on the Windows dev box (golem_3,
> the same PC in dual boot), or better on a clean Windows 11 VM. The agent runs the checks below with the user,
> **fills in the "Results" section at the end of this file** (and nothing else, unless a fix is needed — then say
> which commit), and the Linux session reads it back. Delete this file once its conclusion is copied into
> `docs/installer.md` §1 bis.

## What to test

[installer.md](installer.md) §1 bis, CODED 2026-12-01: `golem-setup.exe`, the file a musician downloads and
double-clicks. Cross-built under Linux (MinGW-w64), **never run on Windows**. It is **not code-signed** on purpose
(maintainer's decision): SmartScreen warns, and that is expected. What we do not know: what Edge and Defender do
with it, whether it starts the bootstrap, and whether the failure path stays readable.

Where to get it, in this order:

1. From the release, once the maintainer has attached it to v0.7.5
   (`tools/build_setup_exe.py v0.7.5 --upload --sign ~/.ssh/golem_release.pub`, his terminal):
   `https://github.com/Goldoralf/golem/releases/latest/download/golem-setup.exe` — **downloaded with Edge**, so that
   the file carries the "from the Internet" mark SmartScreen reads.
2. Otherwise the CI artefact `golem-setup-exe` of the last green run of `main` (job *Windows setup file*). That one
   is a development build: it installs the latest release, not a pinned tag. Downloaded the same way, through Edge.

## The checks

1. **The download.** Note what Edge says (a "not commonly downloaded" warning, a block, nothing) and whether Defender
   removes the file. If Defender flags it: the **exact threat name** (`Get-MpThreatDetection | Select -Last 1`).
   Then a scan of the file: `Start-MpScan -ScanType CustomScan -ScanPath <file>`.
2. **What it carries**, without running it: `golem-setup.exe --about` in a terminal. It prints the tag and the
   SHA-256 of the embedded bootstrap. Compare with `git show v0.7.5:provision/bootstrap.ps1` hashed (for the release
   file). Right-click ▸ Properties ▸ Details: description, version 0.7.5.0, product golem.
3. **The signature**, for whoever wants it: download `golem-setup.exe.sig` next to it, then
   `cmd /c "ssh-keygen -Y verify -f provision\release-signers -I golem -n git -s golem-setup.exe.sig < golem-setup.exe"`
   from a golem clone. Expected: `Good "git" signature for golem`.
4. **A dry run from Explorer** (nothing installed): `setx GOLEM_INSTALLER_DRY 1`, then double-click the file in
   Explorer. Expected, in order: SmartScreen "Windows protected your PC" (photograph the text) ▸ *More info* ▸
   *Run anyway*; a console titled *golem setup* with the three lines about the missing signature; the bootstrap's
   lines (Python found, `golem v0.7.5`, `signed file list verified (N files)`); the installer opens in its own window
   in dry mode; the console says it can be closed and goes away after a few seconds. Afterwards:
   `reg delete HKCU\Environment /v GOLEM_INSTALLER_DRY /f`.
5. **The failure path**: Wi-Fi off (or unplug), double-click again. Expected: the console **stays open** on the
   bootstrap's error and `Press Enter to close this window.`
6. **Nothing left behind**: `%LOCALAPPDATA%\golem-installer\setup-v0.7.5.ps1` (or `setup-dev.ps1`) is gone after each
   run.
7. **On a clean VM only**: a real install end to end from the file, to the first sound — the same path as the
   one-line install, so nothing new is expected; note anything that differs.

## Results

Run on 2026-12-01 from the Linux dev box, on the `golem-win` VM (`provision/vm/win.sh`, snapshot `bare-windows`:
Windows 11 Enterprise evaluation 26100, Defender on, signatures updated first), file from the v0.7.5 release.

1. **The download.** Not done through Edge: downloaded with `Invoke-WebRequest`, then the "from the Internet" mark
   written by hand (`Zone.Identifier`, `ZoneId=3`, the release URL). So Edge's own download bar (a possible "not
   commonly downloaded") is **not** known. Defender: nothing on arrival, `Start-MpScan` on the file finds nothing.
2. **What it carries.** `--about`: `golem setup v0.7.5`, bootstrap 14474 bytes, sha256 `887f3301…6cd` = the hash of
   `git show v0.7.5:provision/bootstrap.ps1`. Details: "golem setup: runs the golem install script and opens the golem
   installer", 0.7.5.0, product golem, GPL-3.0-or-later. File sha256 identical to the release asset.
3. **The signature.** ✗ `ssh-keygen -Y verify` (Windows OpenSSH of the VM) **never returns**, with stdin redirected
   by `cmd /c "… < golem-setup.exe"` or by `Start-Process -RedirectStandardInput` (killed after 30 s). The Windows
   instruction of §1 bis does not work as written; verify on Linux/macOS, or find another Windows command.
4. **Dry run from Explorer.** ✓ SmartScreen, exact text: "Windows protected your PC" / "Microsoft Defender SmartScreen
   prevented an unrecognized app from starting. Running this app might put your PC at risk." / link "More info",
   button "Don't run". After More info: "App: golem-setup.exe", "Publisher: Unknown publisher", buttons "Run anyway" /
   "Don't run". Then a console tab *golem setup* (Windows Terminal) with the three lines about the signature,
   `installing Python 3.12.10 for you only`, `golem v0.7.5`, `release v0.7.5: signed file list verified (2430 files)`,
   the installer in its own window (DRY RUN badge), "You can close this one", and the console went away.
   Detail: the installer window opens **behind** the console until the console closes.
5. **The failure path.** ✓ Network cut (`virsh domif-setlink … down`): eight `curl: (6) Could not resolve host`
   lines, `x download failed (… @ v0.7.5)`, `The setup stopped (code 1)`, the help link, `Press Enter to close this
   window.` — the console stayed open. SmartScreen did not ask again on this second run.
6. **Nothing left behind.** ✓ After each run `%LOCALAPPDATA%\golem-installer` holds only the Python installer and the
   release cache — no `setup-v0.7.5.ps1`.
7. **A real install from the file.** The install itself ✓ (UAC once, 5 min 27, every phase green: Golem Engine as the
   engine, REAPER not ticked). **The first start ✗**:
   - the bridge gave up after 60 s ("REAPER did not start within 60 s" — the text names REAPER while the engine is the
     Golem Engine) and loads no preset; `ardour9-lua` came up later, but nothing recalls bank 00 then;
   - "Restart Golem Engine": the engine restarts (Audio engine ✓ "talking (OSC)", sound card ✓ Dummy), then
     "First preset: bank 00 is still loading after 75 s" and still no preset 3 min later; the bridge logs
     `ardour : aucun retour OSC depuis 20 s — réabonnement` twice;
   - at that restart **Windows Firewall asks** "Do you want to allow public and private networks to access this app?
     — ardour9-lua, Publisher Unknown": the install writes a block rule for REAPER (`install-system.ps1`) but none for
     the Golem Engine. Answered Cancel (two Block rules `ardour9-lua.exe` created by Windows);
   - `%TEMP%\golem-engine.log` was empty for the first start, filled after the restart.
   Not settled here: whether the 60 s miss is only a slow first start in a VM, and why bank 00 never loads after the
   restart. The VM was left as it was for that.

Also seen on the Linux VM the same day (one-line install, Ubuntu 24.04 cloud image): install ✓ in 24 min 47 (sounds
15 min, a snap download reset that cost 5 min and left Chromium out, no retry); the engine does not start in the
install session ("Failed to start IOTaskList thread", real-time limits not yet applied) — after a reboot `golem server`
starts it and bank 00 (`factory-guitar-jazz-box`) is built. The Connect screen says golem.fm is "unreachable — check
the Internet connection" on every unpaired install: `golemfm.status()` never probes without a token, so `reachable`
is always false there (and golem.fm itself answers `404` on `/api/health`: the public site is static today).

## Round 2 — Windows dev box, 2026-12-04

Windows 11 Home 26300 (real PC), file of the v0.7.5 release (`gh release download`), sha256 `9172aef6…09c1`.

2. ✓ `--about`: `golem setup v0.7.5`, bootstrap 14474 bytes, sha256 `887f3301…6cd` = `git show v0.7.5:provision/bootstrap.ps1`.
3. ✓ **The signature works on Windows**, with Windows' own OpenSSH (`OpenSSH_for_Windows_9.5p2`), the exact command of
   check 3 run from a PowerShell in the clone: `Good "git" signature for golem with ED25519 key SHA256:R9hUTiw…tos`,
   exit 0, 0.4 s. A copy with one bit flipped: `Signature verification failed: incorrect signature`, exit -1, 0.4 s.
   The hang of round 1 was the VM's remote harness (no console behind stdin), not the command. `installer.md` §1 bis
   now gives the Windows form (`cmd /c "…"`: PowerShell has no `<`).

1. ✓ **Downloaded with Edge** (the stable `releases/latest/download/golem-setup.exe` link, clicked by the musician):
   nothing abnormal — no block, Defender left the file in place.

Still open: the whole path from a **release that carries the fix**
below — v0.7.5 predates it, so it needs the next tag.

## The fix (2026-12-01)

**Cause — Windows in general, made longer by the VM.** The Golem Engine's launcher (`golem/engine/run.py`,
`scan_vst3`, in the engine package) runs Ardour's scanner on every VST3 bundle it has not seen **before** starting the
engine. On a new Windows that is every bundle (~62–70: golem-fx, Dexed, NAM, sfizz…), each scanner start inspected by
Defender: 2 min 30 in the VM. A real PC is faster, but the same work happens there. No sound card is not the cause (the
engine runs on Dummy in both the failing and the fixed runs). Then two golem bugs turned a slow start into a dead one:
`boot_recall` gave up after 60 s and nothing recalled bank 00 when the engine arrived; and after "Restart Golem Engine"
`_remount_after_restart` had no preset to remount, so it did nothing.

What changed:
- `bridge/recall.py`: `boot_recall` waits for the engine up to `BOOT_ENGINE_WAIT_S` (15 min) and plays the startup
  preset as soon as it answers; past that, the failure names the engine (not "REAPER"). One boot at a time
  (`boot_recall_running`).
- `bridge/monitors.py`: an engine that (re)starts while no preset was ever loaded gets the startup preset.
- `provision/golem_engine.py` `prescan()` + `provision/desktop.py` (Windows): the install runs the engine's own
  `scan_vst3` (its `run.py`, imported in a hidden-console child) after every VST3 is placed — the first start no longer
  waits for it.
- `app/boot-model.mjs`: on a first start (no measured start yet) a late engine says "a first start checks your plugins
  first, it can take a few minutes", and offers no "Restart" for 10 min (a restart began the scan again).
- `provision/windows/install-system.ps1`: firewall rule `GoleM - Golem Engine, no inbound network` (path given by
  `installer/platform_windows.py`, the engine is placed after the elevated step); known to the uninstaller.
- Installer texts no longer say REAPER where the Golem Engine is meant; the Connect screen says "unreachable" only for a
  paired golem.

**Verified** on the `bare-windows` VM, working tree pushed (`win.sh push`), Python installed per user, installer
started **non-elevated** from Explorer (UAC approved once): install ✓ (bridge phase 248 s, of which the plugin check —
`62 new VST3 plugin(s) checked, of 62` — 68 s in an earlier run), firewall rule present, no firewall prompt at the
first start, **bank 00 (`factory-guitar-jazz-box`) recalled 58 s after "Open golem", boot done in 64 s**, the first check
screen opens. Two harness traps on the way, not golem bugs: an installer started from an elevated scheduled task places
`~/opt/golem-engine` with an ACL the normal user cannot read (`run.py: Permission denied`), and its golem window never
opens. Not verified yet: the same from a **release** through `golem-setup.exe` (needs a tag).
