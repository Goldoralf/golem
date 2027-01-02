# Third-party plugin pitfalls

Plugins (NAM, x42 zeroconvo, guitarix, Calf, Vital/Vitalium, sfizz…) run inside REAPER's process: a
plugin bug is a REAPER crash, and a plugin that "loads" may still do nothing. Catalog and per-block
data: `library/catalog/effects.json`, `docs/plugins.md`, `docs/blocks-doctrine.md`.

---

## Read REAPER's stderr first when it dies

**Symptom.** REAPER disappears; `journalctl -k` shows one old segfault or nothing.

**Cause.** Aborts (signal 6: glibc heap corruption messages, failed `assert` inside a plugin) leave
nothing in the kernel log; `apport.log` gives only the signal number. The plugin often names itself
(file and line of an assertion) on REAPER's stderr.

**Rule.** Read in this order: REAPER's stderr log, then `/var/log/apport.log` ("called for pid …
signal N"), then `journalctl -k`. Look in third-party code before rewriting your own. If guessing
fails, instrument the plugin (an in-memory event ring: who calls what, on which thread, timestamped)
rather than theorise.

**Detect.** `/tmp/golem-reaper.log` (REAPER's stdout/stderr, written by `provision/start.sh`),
`/var/log/apport.log`, `journalctl -k`, `/proc/<pid>/maps` (which `.so` is actually loaded).

**Code.** `provision/start.sh`, `provision/autostart/install-autostart.sh` (log redirection),
`bridge/diag.py` (collects it).

---

## x42 zeroconvo: double state restore on a fresh instance crashes REAPER

**Symptom.** About one crash in ten when presets are recalled in quick succession (three rebuilds
in under three seconds). Four signatures for one bug: assertion `clv_online->ready()`, null write in
`Convolver::run_buffered_mono`, `free(): corrupted unsorted chunks`, segfault in REAPER's LV2 work
queue.

**Cause.** The plugin's worker frees "whatever is in `clv_offline`". On a fresh instance there is no
old engine; a second load slips in and the NEW engine is destroyed while being put online. Two state
restores ~40 ms apart are enough — and every `SetTrackStateChunk` re-restores every FX on the track.
Distribution packages also ship it compiled with assertions (an `assert` in the audio thread aborts
the host).

**Rule.** Use the rack's build: upstream commit `05405cb` **plus** `provision/patches/zconvo-retired-engines.patch`.
Upstream covers two restores in a row (x42/zconvo.lv2#12), not a file sent before the first `run()`. `git pull` does
not fix an installed rack: run the install script, restart the audio engine, check `/proc/<pid>/maps`.
`zeroconvo.lv2/golem-build.txt` must end with `+ zconvo-retired-engines.patch`. Before pinning a newer upstream commit, rerun
the reproducer in its three modes.

**05405cb is not enough (2026-12-22, Windows, Golem Engine 9.9-g12).** The engine still died in `zeroconvolv.dll`'s
`run()` (`clv_online->ready ()`, or a `memmove` to NULL in release builds) on every
`check-rig-materialize.py --engine golem-engine --all --only hero --chain 30` run. gdb showed the worker thread in
`CMD_FREE` deleting `clv_offline` while the audio thread's `work_response()` had just put that same new engine online.
05405cb queues a restore that arrives while an engine is pending, but `CMD_FREE` still frees "whatever is in
`clv_offline`". Ardour triggers it with every mono cab on a stereo route: the replicated copy gets two state restores.
On Windows `Convproc::cleanup()` waits with `usleep()`, so the window is milliseconds wide. Our old
`zconvo-retired-engines.patch` closes it and applies unchanged on 05405cb: 3 crashes in 3 runs → 0 in 3. The Windows
engine now builds zeroconvo from source with that patch (golem-engine `golem/tools/win-lv2-deps.sh`,
`golem/tools/windows/zconvo-retired-engines.patch`).

**Linux too (2027-01-01).** The reproducer's `patch` mode fails on 05405cb every time: default state restored, then
`patch:Set` before the first cycle, and the new impulse response is destroyed. That is what the engine does for every
cab. The unmodified Linux engine died once in about 170 chained patch changes (null write in the audio thread); a
prototype with the patched plugin did 300 without a crash. The patch is back in `install-zconvo.sh`.

**Detect.** `./tools/check-recall-stress.sh [N]` (expected: 0 crashes; it brings REAPER down when
the bug bites — never while someone plays). Settings ▸ Licences ▸ Libraries shows
`zeroconvo.lv2 (fixed build)`.

**Code.** `provision/install-zconvo.sh`, `provision/patches/zconvo-repro/`, called by `provision/install.sh`. Reference:
`docs/audit-2026-10-01-crash-convolveur.md`.

---

## NAM LV2: two producers on the LV2 work queue crash REAPER

**Symptom.** Crash on quick patch changes: general protection fault in a NAM layer `Process`,
`double free or corruption`, or a fault inside REAPER's work-queue loop.

**Cause.** `restore()` (main thread) used the instance's scheduler instead of the restore-safe one
the host passes in its features, and `work_response()` — which REAPER also calls on the main thread
when it retires an instance — scheduled work while audio threads used the same queue.

**Rule.** In LV2 code: `restore()` schedules with the `LV2_WORKER__schedule` passed in its features;
`work_response()` schedules nothing (retired objects go to a lock-free slot emptied by the worker).
Use the rack's patched build; `git pull` alone does not install it.

**Detect.** Rapid `POST /api/recall` series across NAM patches; `./tools/check-recall-stress.sh`;
`/proc/<pid>/maps`.

**Code.** `provision/install-nam.sh`, `provision/patches/nam-thread-safe-worker.patch`;
`provision/plugins.sh` must not reinstall the release over the patched binary. Reference:
`docs/audit-2026-10-14-crash-nam.md`. The Windows/macOS VST3 does not use this worker.

---

## Linux: two plugins embedding the NAM core share one registry

**Symptom.** On Linux only, REAPER dies the moment a rig holds both a NAM block and a capture-module
block (`.gcap`); its stderr ends with `terminate called after throwing an instance of
'std::runtime_error' — what(): Config parser already registered for: SlimmableContainer`. The same
patch plays on Windows. Measured 2026-10-25 with the two Titan `.gcap` next to a Fender Super Reverb NAM.

**Cause.** `golem-capture.clap` and the NAM LV2 both compile the NAM core. On Linux the reader exported
it, and `nam::ConfigParserRegistry::instance()::inst` is a GNU *unique* symbol, bound once for the
whole process whatever the plugins' load flags. The second plugin loaded registers its architectures
into the first one's registry and throws. Windows DLLs do not share symbols, so it never shows there.
macOS (weak symbols coalesced by dyld) is unverified.

**Rule.** A plugin golem builds that embeds a third-party library exports only its entry point:
hidden visibility plus a version script (`{ global: clap_entry; local: *; }`).

**Detect.** `nm -D --defined-only golem-capture.clap` lists `clap_entry` alone;
`tests/test_capture_player.py::test_linux_reader_exports_only_its_clap_entry`.

**Code.** `native/capture/CMakeLists.txt` (`UNIX AND NOT APPLE` block), `native/capture/bin/`.

---

## LV2 ports belong to the host: they override restored state

**Symptom.** A plugin's internal state (e.g. a Vital patch) seems never to reload from the chunk;
or a preset loaded with `TrackFX_SetPreset` applies only some settings.

**Cause.** After restoring `state:state`, the host writes its port values: ports reset to defaults
erase the state just restored. Removing port lines (`P`) from the chunk therefore breaks state
restore. `TrackFX_SetPreset` on an LV2 preset applies ports only and ignores `state:state`, even on
presets shipped with the plugin.

**Rule.** Write the chunk with the state AND the ports computed from that state. Verify in the
plugin's INTERNAL state (dump the chunk and re-read the state blob), not in the parameters REAPER
displays — those are the ports, i.e. what the host believes.

**Detect.** Command `chunkdump`; re-read the `stateBinary`.

**Code.** `reaper/Scripts/golem_rig.lua` `chunk_set_vitalium`, `bridge/vital.py`;
`docs/plugins.md` § Vital.

---

## `TrackFX_SetParam` is normalized (0–1) on the NAM VST3

**Symptom.** Writing `12` to an input calibration level sets 60 dBu; writing `1` to an output-mode
enum selects the wrong entry.

**Cause.** On the official NeuralAmpModeler VST3, `TrackFX_SetParam` takes normalized values, not
native ones. Writing 0/1 to switches and to the first enum entry happens to work, which hides it.

**Rule.** For any non-binary setting on a VST3, target the displayed value (dichotomy), or read the
parameter's min/max and taper first with `fxparams`. Do not trust comments that claim "native
values".

**Detect.** `fxparams` / `fxset`; `./tools/check-core-parity.py`, `./tools/check-native-nam.py`.

**Code.** `reaper/Scripts/golem_rig.lua` `load_native_core`, `set_norm_to_target`.

---

## Same plugin family, different sound per OS

**Symptom.** The same preset is quieter or saturates differently on Windows/macOS than on Linux; an
A2-format NAM capture plays the dry DI on Windows/macOS with no error.

**Cause.** The NAM LV2 (Linux) calibrates input (`12 − input_level_dbu`) and normalises output; the
official VST3 does it only if configured to. The VST3 applies a fixed −18 dB to any IR, x42 none.
The last published VST3 binary cannot read the A2 (`SlimmableContainer`) architecture and passes the
signal through silently.

**Rule.** Configure the VST3 like the LV2 (calibrate input at 12 dBu, normalized output, +18 dB on the
IR-only instance). Read the capture's `architecture` from the file — not from its name — and refuse
A2 where the core cannot read it; publish the limitation (`caps.nam_unreadable`). Re-measure parity
before lifting the restriction.

**Detect.** `./tools/check-core-parity.py` (null depth and per-third-octave difference).

**Code.** `reaper/Scripts/golem_rig.lua` `load_native_core`; `bridge/rig.py` `_wrong_kind_for_os`;
`bridge/compile_rig.py` `_native_core_for`. Reference: `docs/audit-2026-10-01-parite-coeurs-os.md`.

---

## Installed is not validated: quarantine is data

**Symptom.** A plugin that is "already installed" crashes REAPER on patch load or block removal, or
freezes the engine when switched on.

**Cause.** Plugins reach patches (including AI-generated ones) without ever being tested on the rig.

**Rule.** Before offering a block: put it alone in an empty lane, rebuild twice, and run the stall
test. A faulty plugin is quarantined in the catalog data — removed from the drawer, from the
external AI vocabulary and from compilation, with one warning per dropped block. When the quarantine
list changes, notify downstream consumers that keep their own copy of the catalog.

**Detect.** `./tools/check-block-stall.py --catalog` / `--rig`; `./tools/check-recall-stress.sh`.

**Code.** `library/catalog/effects.json` (`quarantine`), `bridge/rig.py` `_drop_quarantined`,
`bridge/blockstatus.py`, `bridge/tones_jobs.py`, `app/page-designer.js` (drawer).

---

## IR files can contain an echo

**Symptom.** "A delay with one repeat" on a preset where every time-based effect is off.

**Cause.** Some cabinet IR `.wav` files contain a second impulse hundreds of ms after the first.

**Rule.** Read every IR at compile time and cut the cached copy before a late impulse; name the
faulty packs.

**Detect.** `./tools/check-irs.py`.

**Code.** `bridge/compile_rig.py` `ir_late_impulse` (compile guard), `bridge/ir_quality.py` (`scan`,
`echo_of`: per-pack verdict for the library and drawer badges), `bridge/rigstatus.py`.

## The NAM plugin already normalises its output

**Symptom.** Captures play at uneven levels although "loudness is normalised": a loud capture comes out too quiet, a
quiet one too loud, by `-18 - loudness` dB.

**Cause.** The NAM LV2 always adds `-18 - metadata.loudness` by itself, and golem_rig sets the desktop VST3 amp core to
`OutputMode = "Normalized"`. `compile_rig` added the same trim to the `output` knob, so it applied twice (61 of the 97
captures of one rack were more than 3 dB off). Found 2026-12-14 by rendering one capture with only `loudness` edited.

**Rule.** Never trim by `metadata.loudness` in the compile: the plugin already does. The compile trims only what the
plugin leaves raw, plus the **played level** of a guitar head (2026-12-20): a nearly linear capture normalised by its
training loudness plays 20 dB under a saturated one with a real guitar. That trim is measured by rendering a real DI,
never read from metadata. See [nam-play-level.md](../nam-play-level.md).

**Code.** `bridge/compile_rig.py` (`_raw_output_types`, `_normalize_raw_outputs`, `_play_level_trims`),
`bridge/nam_play_level.py`. A preset balanced by ear on an old level keeps it with `tools/keep-nam-levels.py`
(`--played` for the played level).

## A cabinet IR has whatever level its author gave it

**Symptom.** Head + cab patches hit the limiter and play 12 to 20 dB louder than full-rig captures; changing the cab
changes the volume.

**Cause.** An IR file carries its own gain: −0.1 to +20.5 dB (median +14.5) over the 22 cabs of one rack. The x42
convolver applies it as is, and golem_rig undoes the official NAM's own −18 dB, so every system was as loud.

**Rule.** The cached copy of a cab IR is brought to 0 dB (pink noise, 80 Hz to 8 kHz). Never write that gain into a
preset: the `level` knob is the musician's. An `ir-fx` block keeps its file untouched.

**Code.** `bridge/compile_rig.py` (`ir_gain_db`, `_ir_levelled`, `_safe_asset`). A preset balanced by ear on the old
level keeps it with `tools/keep-nam-levels.py --cabs`.

## A JUCE VST3 destroyed on another thread waits forever

**Symptom.** On the Golem Engine, after a patch with a Dexed or Vital is replaced, no knob, pedal or transport command
works until the engine restarts. The sound goes on.

**Cause.** A JUCE plugin waits, when destroyed, for the thread that created it (`MessageManagerLock`). Ardour's OSC
surface keeps its strips until its next refresh, so it could drop the last reference: the plugin was destroyed on the OSC
thread, which never came back (2027-01-02, gdb).

**Rule.** The engine's watcher keeps a reference to every removed VST3 (`GRAVE` in `golem_watch.lua`) and drops it 60 s
later, on its own thread. It keeps the **plugin**, never the processor around it: that one still points at its
destroyed route, and reopening the card crashed. Loop on `get_count ()`: `plugin (n)` past the end returns the first
plugin, not nil, and a loop "until nil" fills the memory of the whole machine.

**Detection.** `tools/check-engine-ardour.py --only swap` turns a knob after each replacement; `--only rig` reopens the card.
