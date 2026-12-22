# Windows test of NAM LV2 0.2.4 in the Golem Engine 9.9-g12 — handoff note (2026-12-19)

> **Status: RESULTS IN (2026-12-22): the engine crashes are fixed in 9.9-g13, see the last section.** Written on the Linux dev box for the agent session that opens on the Windows dev box (golem_3,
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

Run 2026-12-21 on the Windows dev box by the agent, after `git pull` (8caa3c78) and `provision.desktop setup` (engine
9.9-g12, golem-fx 0.8.4, NAM VST3 0.8.2 golem). The installed engine is in `%USERPROFILE%\opt\golem-engine`, not
`%USERPROFILE%\golem-engine` as written above.

| # | Result | Detail |
|---|---|---|
| 1 | PASS | `opt\golem-engine\lib\lv2\neural_amp_modeler.lv2\neural_amp_modeler.ttl`: `lv2:microVersion 4;` |
| 2 | FAIL (5 runs) | Run 1: `prise : un rappel PENDANT la prise ne la coupe pas` and `écoute : la DI est rendue…`. Run 2: **engine crash** `FAIL le moteur est resté vivant — luasession exited with code 3221226356 (0xC0000374)` (heap corruption) right after section `standard` (all its checks ok), before `tuner`; `engine.log` lost (run without `--keep`). Runs 3–5 (`--keep`): `écoute : la DI est rendue…` each time — the file lasts 2.22–2.24 s for 2.0 s + 0.6 s of tail (the bench wants 2.3–3.6); the 220 Hz check passes. The watcher ends the render on the wall clock from `request_roll` (`P.until_s`), so the transport's late start eats ~0.4 s of tail. Run 4 also: `backing : boucle A/B — la lecture reste entre 20 et 21,5 s — [… 20.3, 0, 21.0 …]` (one 0 sample). No earlier full Windows run to say whether `écoute` is new with g12 |
| 3 | PASS | `check-rig-materialize.py --engine golem-engine --chain 30`: 30 `ok series`, `53 patches materialized, 0 failed, 0 skipped`. **Tool fix needed first** (uncommitted on the box, `tools/check-rig-materialize.py`): it launched `bash run.sh`, and `bash` from Python on Windows is WSL's (`execvpe(/bin/bash) failed`); it now runs `run.py` with the current Python like the bridge, and its `--engine-dir` default falls back to `~/opt/golem-engine` |
| 4 | FAIL once, then PASS ×2 | `--all --chain 30` (59 patches: factory + 6 of the box's): `FAIL series 9: factory-drums-studio-rock → scene C → factory-keys-cathedral-piano → scene D → factory-drums-lofi — REAPER died`. `engine.log`: `scène appliquée SANS rebuild (D)`, `fluidsynth: warning: No preset found on channel 9 [bank=128 prog=0]`, then `luasession exited with code 3221225477 (0xC0000005)` during the recall of `factory-drums-lofi` (no NAM in that patch); the bridge restarted the engine (`restart (crash)`). Replayed twice with the same seed (`--all --chain 10`): series 9 ok both times — intermittent |
| 2 (rerun) | FAIL — `écoute` only | Rack stopped, 10 more runs (`--keep`). **No crash in 10.** Runs 1–5 also failed `le limiteur travaille` and `prise du mix limitée` (lane at −30.9 instead of −18.6 dBFS): **a bench bug, fixed** — `_cached()` matched `*_<name>` and picked the rack's normalised IR copy `131783f0_0dB_16---palmer-….wav` (written at the first recall of a patch with that cab, "Cab IRs play at one level"), sorted before the original; it now takes `<hash>_<name>` exactly. Runs 6–10 with the fix: only `écoute` (10/10, same short file); run 9 also `prise : le fichier MIDI est calé sur la prise` (first note at 0.87 s) and its companion check, once. Tally for the day: **1 crash (0xC0000374) in 15 adapter-bench runs** |
| 4 (rerun) | FAIL 2 of 3 | `--all --chain 30 --seed 1/2/3`: seed 1 `FAIL series 12 … REAPER died`, seed 2 `FAIL series 1 … REAPER died`, seed 3 30/30 ok. Both deaths `0xC0000005`, both during the rebuild **right after `rig patch:factory-guitar-funk-clean`** (log: `carte : 8 entrée(s)…`, `gate : clé <- entrée 1`, then the exit). With the morning one (right after `factory-keys-cathedral-piano`), **3 access violations in 6 `--all` runs, every one in the rebuild that follows a patch carrying a sampled instrument** (Funk Clean's drums block, Cathedral Piano's SFZ piano) — the same family as the adapter-bench crash after the standards section. Never on a NAM recall. The factory-only `--chain 30` passed twice (seed 0) |
| 6 (rerun) | PASS | g11 kept by the setup in `~\opt\golem-engine.prev`; the rack started on it with `GOLEM_ENGINE_DIR` (no auto-update then, `golem_engine.needed()`), alternated g11/g12/g11/g12, AudioBox ASIO 512, idle input, 40 s per patch. `dsp_load` median — Texas Shuffle (A2): g11 29.8 / 29.4 %, **g12 23.0 / 25.7 %**; Funk Clean (A1): g11 26.9 / 25.8 %, g12 27.5 / 24.2 %. g12 equal or lower; ~15 % less on the A2 capture |
| 5 | PASS | Rack on the Golem Engine, AudioBox ASIO, buffer 512, maintainer playing. Setlist factory-guitar at the foot: A2 Texas Shuffle and A1 Funk Clean, 8 scene changes, then 10 quick patch changes (slots 10 → 1, five of them A2). Same engine PID throughout, no crash; heard: sound on every patch, no gap. Recalls 415–683 ms, scenes without rebuild. Two findings: (a) **7 of the 10 patches were rebuilt twice in the same second** (`rig patch:… en 426 ms` twice, `presets/.watch.log` 15:54:41–15:55:26) while the bridge logs one `PC → recall slot` per press — a doubled rig_recall, ~0.5 s each; (b) the engine's counters rose during the round (`xruns_all` 36 → 119, `late_cycles` 18 → 102) with `xruns` = 0 and nothing heard — counted during the rebuilds |
| 6 | PARTIAL | g12 only (g11 not at hand). `dsp_load` median while playing: Texas Shuffle (A2) 24 %, Funk Clean (A1) 27 %, Jazz Box 25 %; short peaks right after recalls (Squeal Lead 77 %, Funk Clean scene C 67 %, back to ~35 % within 5 s) |
| 7 | PASS | **Third playback (16:12:01, 110 s)**: the watcher logs `section à 58.03 s : tempo 86.86 BPM`, `section à 85.64 s : tempo 88.26 BPM`, `section à 101.95 s : tempo 87.94 BPM` against the map's 58.0 / 85.6 / 101.9 s, and the clock witness follows 85.27 → 86.86 → 88.26 → 87.94; the maintainer heard the click stay on the stems. Earlier attempts, kept for the record: no factory song carries a tempo change and a preset; used Cherub Rock (the only song with a preset here; map 85.27 → 86.86 at 58.0 s → 88.26 at 85.6 s). The watcher loads the map (`carte de tempo : 12 section(s) — 0.0 s 85.27 · 58.0 s 86.86 …`), the preset tempo yields to it (`tempo 88.0 BPM noté, pas posé : la carte de la chanson mène`) and the unload restores it. The maintainer heard the click on the stems. **But both playbacks rolled only 26–28 s** (16:07:59–16:08:27, 16:10:40–16:11:07), so no section change was reached and the clock witness stayed at 85.27: the change at the bar is **not measured**. Whether the stop at ~27 s was by hand is not known. Paranoid Android (92.7 → 81.8 BPM at 18.1 s) is the right song for this check once it has a preset |

Reading: no crash in the NAM bench itself (check 3, 30 series), but **two engine crashes in ~10 benches**, neither on
a NAM recall: 0xC0000374 after the standards section of the adapter bench, 0xC0000005 recalling a fluidsynth drum
patch. Not reproduced on demand. Whether g11 crashed the same way was not measured. On the real card with the
maintainer playing (checks 5–7), no crash and no audible gap; the tempo follows the song's sections. Open: the
doubled rig_recall on foot patch changes.

**After the reruns (2026-12-21 evening):** NAM 0.2.4 itself looks sound on Windows: no crash on a NAM recall in any
bench, and less CPU on A2. The crashes were blamed on a sampler teardown. **That was wrong**: see below.

**The crashes, found and fixed (2026-12-22, night).** Status: **CODED** in golem-engine (uncommitted on the box,
installed by hand into `%USERPROFILE%\opt\golem-engine`), to ship in the next engine release. Caught with gdb attached to
the engine during the benches; the full account is in golem-engine `golem/tools/windows/README.md`, "Engine crashes,
2026-12-21/22". There were two bugs, neither in NAM 0.2.4 nor in golem:

1. **An LV2 dll unloaded under a live instance** (crash in `LV2Plugin::activate`). lilv's per-library instance count
   has no lock; old rig instances are freed on one thread while the watcher creates new ones, and Windows really
   unloads the dll. Fixed by a mutex around lilv instantiate/free in `libs/ardour/lv2_plugin.cc`, plus one never-freed
   instance per LV2 library in `golem_watch.lua` (`LV2PIN.keep`).
2. **The x42 IR convolver (the `cab` block) frees the engine it is putting online.** It happens whenever a mono cab
   sits on a stereo route: Ardour replicates the plugin and restores the copy's state twice. The Windows engine shipped
   the official 0.7.2 build. Upstream 05405cb narrows the race but does not close it; golem's old
   `zconvo-retired-engines.patch` does ([pitfalls/plugins.md](pitfalls/plugins.md#x42-zeroconvo-double-state-restore-on-a-fresh-instance-crashes-reaper)).
   The engine's `win-lv2-deps.sh` now builds zeroconvo from 05405cb plus that patch. It also builds NAM from v0.2.4 plus
   golem's worker patch, for parity with Linux; that one is not proven needed on Windows.

Measured with all of it installed:

| Bench | Before | After |
|---|---|---|
| `check-rig-materialize --all --only hero --chain 30`, seeds 1–3 (the reproducer) | 3 engine deaths in 3 | 0 in 3, 30/30 each (built with assertions on) |
| `check-rig-materialize --all --chain 30`, seeds 1–4 | 3 deaths in 4 (and 3 in 6 the day before) | **0 in 4, 30/30 each**, 59 patches |
| `check-engine-ardour.py` | 1 crash in 15 runs, then 1 in 3 | 0 in 3. Still failing: `écoute` (the short render, a separate bug) and once `looper : décompte…` |

Still open:
- The `écoute` render is ~0.4 s short: the watcher ends it on the wall clock (`P.until_s`).
- Foot patch changes rebuild the rig twice (check 5).
- **Linux**: `install-zconvo.sh` pins 05405cb without the patch. The race is the same there, with a narrower window. Run
  the reproducer on the Linux engine and decide whether to put the patch back.
