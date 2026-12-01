# Windows test of `golem-setup.exe` — handoff note (2026-12-01)

> **Status: TO RUN** — written on the Linux dev box for the agent session that opens on the Windows dev box (golem_3,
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

_(to be filled in by the Windows session)_
