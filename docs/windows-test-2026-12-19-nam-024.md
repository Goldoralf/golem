# Windows test of NAM LV2 0.2.4 in the Golem Engine 9.9-g12 — handoff note (2026-12-19)

> **Status: TO RUN.** Written on the Linux dev box for the agent session that opens on the Windows dev box (golem_3,
> the same PC in dual boot). The agent runs the checks below with the user, **fills in the "Results" section at the
> end of this file** (and nothing else, unless a fix is needed: then say which commit), and the Linux session reads it
> back. This test comes **before the next golem release**. Delete this file once its conclusion is copied into
> [audit-2026-10-14-crash-nam.md](audit-2026-10-14-crash-nam.md) §5 and [platforms.md](platforms.md).

## What changed

- **NAM LV2 0.2.3 → 0.2.4** (upstream release of 2026-12-18): a NeuralAudio update with faster WaveNet, NAM A2 for
  dynamic WaveNet, and support for sequential and linear (IR) NAM models. The plugin's own source (`src/nam_plugin.*`)
  did not change.
- **Linux (REAPER)**: golem's patched build moves to 0.2.4 (golem-binaries `linux-plugins-v4`). Benched twice on
  Linux with `tools/check-rig-materialize.py --chain 30`: 53 factory patches, 30 bursts, no failure.
- **Windows, under REAPER: nothing changes.** REAPER on Windows plays NAM through the **VST3** (golem build 0.8.2),
  not the LV2.
- **Windows, under the Golem Engine: this is what to test.** The engine package carries its own NAM LV2 in
  `lib\lv2\neural_amp_modeler.lv2`. From **9.9-g12** it is the upstream **0.2.4** `win_x64` zip
  (`golem-engine` `golem/tools/win-lv2-deps.sh`, SHA-256 `e5724d00…f9eed`). It is the **unpatched** upstream build:
  golem's crash patch (two producers on the LV2 work queue) is only in the Linux build. Whether the engine's worker
  exposes the same race has **never been measured** on Windows.
- g12 also carries three engine changes already used by golem `main`: the click follows the song's bar map (tempo per
  section), the clock witness publishes the tempo the engine hears, and a command arriving during the watcher's tick
  wait is read right away.

## Before you start

1. `git pull` in the golem clone, so the engine pin reads **9.9-g12** (`provision\windows\pins.json`, key
   `golem_engine`).
2. Update the engine: Settings ▸ Audio Engine (or the installer's update), until `~\golem-engine` holds g12. Check:
   `lib\lv2\neural_amp_modeler.lv2\neural_amp_modeler.ttl` reads `lv2:microVersion 4`.
3. Nobody plays during checks 3 and 4: they rebuild the rig in a loop (dummy card, no sound).

## The checks, in this order

| # | What | How | Expected |
|---|---|---|---|
| 1 | Version in place | The `.ttl` line above | `lv2:microVersion 4` |
| 2 | Engine bench | From `<golem>`: `set "PYTHONUTF8=1"& .venv\Scripts\python tools\check-engine-ardour.py --engine-dir %USERPROFILE%\golem-engine` (rack **not** on the Golem Engine meanwhile: OSC 3819 is shared) | Ends with `OK`. Copy any `FAIL` line in full |
| 3 | **Crash bench, the point of this test** | `.venv\Scripts\python tools\check-rig-materialize.py --engine golem-engine --chain 30` | `… patches materialized, 0 failed` and 30 `ok series` lines. This bench has run with `--engine golem-engine` on Linux; on Windows it is its first run, so a tool error (not an engine crash) is a finding too. If the engine dies: note the series number, the last patch, and the engine's log |
| 4 | Same bench, A2 and heavy captures | Same command with `--all` if the box holds its own patches with A2 captures | No failure |
| 5 | By ear, on the real card | Switch the rack to the Golem Engine, play two NAM patches (one A1, one A2) and change patch quickly with the foot, ten times | Sound on each patch, no dropout longer than a scene change, no crash |
| 6 | CPU | Same patch under 9.9-g11 (if still at hand) and 9.9-g12: the System page's *cores* tab, line *Engine load* | g12 equal or lower (faster WaveNet). A figure for each |
| 7 | Tempo per section | A song with two tempos (Songs ▸ a factory song with a tempo change), click on, under the Golem Engine | The click changes tempo at the section, on the bar |

## If something fails

- **The engine dies during check 3 or 5**: that is the Linux race, on Windows. Copy the engine's log and the series
  line, and **do not retry blindly**: say it to the Linux session. The fix would be to build the patched NAM for
  Windows in `win-lv2-deps.sh` (the patch is in golem-binaries `patches/nam-thread-safe-worker.patch`) and release
  9.9-g13.
- **A capture does not load (silence on one patch only)**: copy the capture's id and whether it is A1 or A2.
- **Fall back**: the previous engine is 9.9-g11 (NAM 0.2.3); golem's `tools/bump.py golem-engine 9.9-g11 --system
  windows` puts the pin back.

## Results

*(to fill in on Windows: one line per check — PASS / FAIL / NOT RUN, with the figures and the exact lines)*

| # | Result | Detail |
|---|---|---|
| 1 | | |
| 2 | | |
| 3 | | |
| 4 | | |
| 5 | | |
| 6 | | |
| 7 | | |
