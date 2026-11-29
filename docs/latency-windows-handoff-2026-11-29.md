# Latency measured with a cable on Windows — handoff note (2026-11-29)

> **Status: TO READ** (guided session run under REAPER and the Golem Engine, §8) — written on the Windows dev box for the agent session on the Linux dev box (the same PC, dual
> boot). Two uses: (1) the Linux session reviews what was coded on Windows; (2) it is the **source material for a
> golem.fm Workshop article** on latency, so everything is noted here, figures and dead ends included. Delete this file
> once the article is written and its durable parts are in [`latency-windows.md`](latency-windows.md) and
> [`low-latency-linux.md`](low-latency-linux.md).

## 1. What happened today

1. `git pull` on Windows brought the Linux work of 2026-11-28: the cable measurement (`tools/check-roundtrip.py`,
   `bridge/roundtrip.py`, the guided screen `bridge/latency_check.py` + `app/latency-check.js`). It was **Linux only**:
   `roundtrip.py` loads `libasound.so.2`, `latency_check._available()` refused any other OS, and the screen hid
   « Measure latency… » on desktop installs.
2. The user asked for a Windows version, **without touching the Linux code** ("it works"). Coded the same day (§3).
3. Measured the Volt with a cable under Windows (§4), at 12:51 local time. The figures match a hand measurement made on
   2026-11-25 with a scratch script.
4. In progress while this note was written: the user is running `golem desktop` and the **guided session** from the
   screen. Its result goes in §8.

Nothing is committed yet: the work is in the Windows working tree on top of `06635d49`.

## 2. Box and versions

| | |
|---|---|
| PC | Dev laptop, Intel i9-13900H (hybrid P/E cores), dual boot Linux / Windows 11 Home (build 26300) |
| Card | Universal Audio Volt 276, USB. ASIO driver « Universal Audio Volt » (Thesycon based), **safe mode off** (`AsioSafeMode = 0`, set on 2026-11-25) |
| Driver buffer range | min 8, max 2048, preferred 256, granularity −1 (powers of two) — read through `PaAsio_GetAvailableBufferSizes` |
| golem | `main` at `06635d49` (tag `v0.7.4`) + the uncommitted Windows work |
| Golem Engine | 9.9-g8 (installed package, `~\opt\golem-engine`) |
| golem-fx | 0.8.2 (58 plugins) |
| sounddevice | 0.5.6 (PortAudio DLL with ASIO, `libportaudio64bit-asio.dll`) |
| Sample rate | 48 kHz everywhere |

## 3. What was coded on Windows

The Linux path is untouched: `bridge/roundtrip.py` and the ALSA branch of every caller behave exactly as before (the
existing Linux tests pass unchanged, except one that asserted Windows is refused — it now asserts macOS is refused).

| File | What |
|---|---|
| `bridge/roundtrip_asio.py` (new) | The Windows core, **same interface** as `roundtrip.py` (`levels`, `measure`, `row`, `parse_sizes`, `save`, `Busy`). Reuses `roundtrip._burst`, `_lag`, `_peak_db`, `row`, `save`: same sweep, same correlation, same median of ten clicks. Adds `held()` (REAPER / Golem Engine running), `channels(dev)` |
| `bridge/latency_check.py` | `_rt()` picks the core per OS, `_dev()` gives `hw:<card>` (Linux) or the ASIO driver name (Windows). On Windows: the card is `reaper.ini` `asio_driver_name`; after stopping the engine it waits up to 8 s for the driver to be released, then asks the driver its real channel count; `status()` carries `backend: "asio"` |
| `bridge/monitors.py` | `_asio_measured(sr, buf, overridden)` reads `roundtrip_asio.profile(driver)`: on Windows, the cable figure at the open buffer (REAPER `BSIZE` or the Golem Engine's buffer) replaces what the driver declares; never when the driver imposes its own buffer. `audio_metrics.source` reads `measured` |
| `app/page-soundcard.js` | « Measure latency… » also shown when the card backend is ASIO |
| `app/latency-check.js` | ASIO: column « Buffer » instead of « Buffer × periods », plus « Driver says » |
| `app/page-live.js`, `app/page-system.js` | Tooltip / label for the `measured` source |
| `tools/check-roundtrip.py` | Runs on both OSes (Windows: ASIO, default sizes 64/128/256/512 × 2, prints what the driver declares) |
| `bridge/requirements.txt` + `.lock` | `sounddevice==0.5.6; sys_platform == "win32"` (+ `cffi`, `pycparser`). The lock regenerated with the documented `uv pip compile --universal --generate-hashes --python-version 3.12` command: **only these three entries were added**, all with the `win32` marker — a Linux install from the lock is unchanged |
| `tests/test_latency_asio.py` (new) | 11 tests on a fake PortAudio that loops the output back to an input with a known delay (finds it to the frame), level step, missing driver, refused size never measured, double buffer only, busy driver, measurement stored outside the card registry and read back by the display, the guided session on Windows. Runs on Linux too (CI) |
| `docs/latency-windows.md` (new) | The durable doc: decisions and the measured table |

### Decisions (also in `latency-windows.md`)

- **ASIO through PortAudio (`sounddevice`)**, not a hand-written ctypes ASIO host: the wheel ships a PortAudio built
  with ASIO; it is the same layer the Golem Engine uses on Windows, so the figure is the engine's. A ctypes host means
  COM, vtables and callbacks: hundreds of fragile lines. (`bridge/asio_probe.py` already does a little COM to read
  buffer sizes; that was enough for a probe, not for a stream.)
- **Always in a separate process** (`python -m bridge.roundtrip_asio '<json>'`): `import sounddevice` initialises
  PortAudio, which **loads every ASIO driver installed** (here: ASIO4ALL, Realtek ASIO, ReaRoute, Volt). A driver that
  crashes must not take the bridge down. Same rule as `asio_probe.py`.
- **Buffer sizes only, written `128x2`**: ASIO is always double-buffered, there are no periods. The key is the one
  `config/cards/<card>.json` `roundtrip` already uses on Linux; anything other than `x2` is refused.
- **A size the driver does not open is never measured**: PortAudio would adapt by adding its own buffer and the figure
  would be stored under the wrong size. Seen on 2026-11-24: the Volt ran 512 when golem asked for 256.
- **The card must be free**: most ASIO drivers are single-client. Engine running → refused.
- **Stored in `config/cards/asio/<driver>.json`**, outside the card registry. The first version wrote a minimal record
  into `config/cards/<id>.json` (the registry did not exist on Windows); the Mode page then offered the Volt **twice**
  (« Universal Audio Volt » and « asio:Universal Audio Volt »), seen on a 1024 × 600 screenshot after the guided
  session. Moved the same day; the stray record was migrated and deleted. Lesson: a local file under `config/cards/`
  is not neutral, the registry globs it.

## 4. Measured today — Windows, ASIO

`tools\check-roundtrip.py --out 2 --in 2 --sizes 32x2,64x2,128x2,256x2,512x2`, golem stopped (no REAPER, no engine),
cable from the Volt's output 2 to its input 2, direct monitor off, input at line level. Ten clicks per size.

| Buffer | Round trip | Frames | Two buffers | Remainder ("card") | The driver declares (in + out) | Driver short by |
|---|---|---|---|---|---|---|
| 32 | **5.90 ms** | 283 | 1.33 | 4.56 | 3.67 | 2.23 |
| 64 | **6.69 ms** | 321 | 2.67 | 4.02 | 4.33 | 2.36 |
| 128 | **9.02 ms** | 433 | 5.33 | 3.69 | 6.67 | 2.35 |
| 256 | **13.69 ms** | 657 | 10.67 | 3.02 | 11.33 | 2.36 |
| 512 | **23.12 ms** | 1110 | 21.33 | 1.79 | 20.67 | 2.45 |

- All ten clicks on the same frame for every size, except the **first 128 run**: spread 6 frames (426 median), flagged
  « uneven » and not saved. Two re-runs right after: 433 frames both times, spread 0. Cause of the first spread not
  investigated (one run, nothing else running).
- **The driver's declared latency is ~2.3 ms short at every size**: what golem displayed before (since engine g7) was
  the driver's figure. It leaves out the AD/DA converters and whatever the driver/USB adds.
- **The remainder shrinks as the buffer grows** (4.6 ms at 32 → 1.8 ms at 512). On Linux it was roughly constant
  (3.2–5.2 ms, larger at small periods). On Windows the split assumes exactly two buffers; on this driver the remainder
  is not constant — cause not measured. **The round trip is the figure; the split is indicative.**
- Not measured today: whether the engine **plays** cleanly at 32 or 64 on Windows. Measuring the cable only needs one
  PortAudio stream with no plugins; a rig is another matter (§5).

### The level step found a wrong assumption

The test tone on **output 1** came back nowhere (inputs −65.7 / −67.6 dBFS: noise). On **output 2** it came back on
input 2 at **−15.5 dBFS** (the tone leaves at −12). The cable was on output 2, not output 1 as planned. Without the
level step the measurement would have said "no return" five times. Good material for the article: the guided screen
does this step first for that reason.

## 5. History on this box (for the article)

### 2026-11-25 — first cable measurement on Windows (scratch script, no golem code)

A throwaway script (`sounddevice`, `SD_ENABLE_ASIO=1`, output 1 → input 2 that day), golem stopped:

| | 64 | 128 | 256 | 512 |
|---|---|---|---|---|
| Thesycon **safe mode ON** | — | 10.9 ms | 16.7 ms | — |
| **Safe mode OFF** | 6.7 ms | 9.0 ms | 13.5 ms | 22.9 ms |

Today's figures (6.69 / 9.02 / 13.69 / 23.12) reproduce the safe-mode-off row within 0.2 ms, with the new code. **Safe
mode costs ~2–3 ms** on this driver (it adds a safety buffer); golem's Health has a « Thesycon safe-mode tip » since.

### 2026-11-25 — why the Golem Engine crackled below 256 on Windows

Not latency but its price: the smaller the buffer, the less time per cycle. The engine was clean at 256, crackled
lightly at 128 and constantly at 64, even on a light patch (Jazz Box).

- Ruled out by measurement: idle routes, DSP thread count, affinity to P-cores, the driver honouring the buffer, an -O3
  build. The engine's `dsp_load` is a peak-hold decaying over ~5 s, not a mean; peaks were 2–4× the average: jitter.
- **Root cause 1 (LatencyMon): the NVIDIA driver `nvlddmkm.sys` 610.62**, DPCs up to 5.5 ms (a 64-sample cycle is
  1.33 ms). Disabling the RTX 4070 in Device Manager (the internal screen runs on the Intel iGPU) → max DPC 0.77 ms.
  Engine peak load on Jazz Box: 256 → 42 %, 128 → 57 %, 64 → 82 % (before: 63–69 / 68–85 / 94–98 %).
- **Root cause 2: golem's own window.** Infinite CSS animations made Chrome recompose at 240 Hz (the Live tiles cost
  134 % of a core); a VU style rewritten on every tile at 20 Hz. Fixed in the app (stepped animations, VU only on tiles
  that show one).

### 2026-11-28 — Linux, same PC, same Volt (from `low-latency-linux.md` §4)

Raw ALSA, capture and playback linked, the way REAPER and the Golem Engine run on Linux:

| Buffer × periods | Round trip | Playback buffer | Card |
|---|---|---|---|
| 256 × 3 | 19.33 ms | 16.00 | 3.33 |
| 256 × 2 | 14.00 ms | 10.67 | 3.33 |
| 192 × 2 | 11.33 ms | 8.00 | 3.33 |
| 128 × 3 | 11.19 ms | 8.00 | 3.19 |
| 128 × 2 | 9.42 ms | 5.33 | 4.08 |
| **96 × 2** | **8.58 ms** | 4.00 | 4.58 |
| 64 × 3 | 9.21 ms | 4.00 | 5.21 |
| 64 × 2, 32 × 3 | xrun | | |

On Linux the old screen said **2.7 ms** at 64 × 3 where the cable said **9.2 ms** (it counted two periods, the engine
opens three, and nothing declares the card's share). The rack now runs 96 × 2 = 8.58 ms, measured.

## 6. Windows vs Linux, same PC, same card

Two periods on Linux = ASIO's double buffer: the rows compare directly.

| Buffer | Windows ASIO | Linux ALSA (× 2) | |
|---|---|---|---|
| 32 | 5.90 ms | — (32 × 3 xruns) | Windows opens it for the cable test; not tried with a rig |
| 64 | 6.69 ms | xrun | Linux could not hold 64 × 2 even for the bare stream |
| 128 | 9.02 ms | 9.42 ms | Within 0.4 ms |
| 256 | 13.69 ms | 14.00 ms | Within 0.3 ms |

- **At equal buffer the two OSes give the same round trip** (±0.4 ms): the latency is the buffers plus the card, not the OS.
- The difference is **how small a buffer holds**: Windows streams 32 and 64 × 2 cleanly for the cable test; Linux
  dropped out at 64 × 2. Whether a full rig holds them on Windows is not measured (§5: after the NVIDIA fix the engine
  peaked at 82 % at 64 on a light patch).
- Caveat for the article: one PC, one card, one day each; the Linux measurement used raw ALSA with `snd_usb_audio
  lowlatency=Y`, the Windows one PortAudio/ASIO with safe mode off.

### 6b. A second Linux machine — golem-57, Ubuntu test laptop, iTwo (relayed by another session, 2026-11-29)

`main` at `77cd3d31`, card iTwo, ALSA, 48 kHz, loopback out 2 → in 2, `bridge/roundtrip.py` (10 clicks per setting).
Run 1 at 15:41 from the guided screen; run 2 up to 512 through `/api/latency-check`.

| Size | Run 1 | Run 2 |
|---|---|---|
| 64x2 | xrun (playback) | xrun (playback) |
| 64x3 | refused (prefill: Broken pipe) | xrun (capture) |
| 96x2 / 96x3 | xrun / xrun | xrun / xrun |
| 128x2 / 128x3 | xrun / xrun | xrun / xrun |
| 192x2 | — | xrun |
| 192x3 | — | **13.06 ms** (627 fr: buffer 12.0 + card 1.06) |
| 256x2 | **11.6 ms** (557 fr: 10.67 + 0.94) | xrun at frame 269312 (~5.6 s) |
| 256x3 | **17.06 ms** (819 fr: 16.0 + 1.06) | **17.06 ms** (819 fr, identical) |
| 384x2 / 384x3 | — | 16.94 / 25.06 ms |
| 512x2 / 512x3 | — | 22.27 / 32.94 ms |

- **The iTwo's own share is constant, 0.94–1.06 ms** (the Volt: 3–5 ms on Linux, a non-constant remainder on Windows):
  for the article, the card matters as much as the buffer.
- Nothing ≤ 128 is clean on that laptop; 256x2 clean once, xrun once; 192x3 is the lowest clean setting in run 2.
- **`saved: false` both times, silently**: config/cards/ does not exist on that machine, so `roundtrip.save()` returns
  None and the screen shows results that are never kept (`monitors.latency_from_hw` has nothing to show). Same root
  as the Windows case (no card record on a machine where the registry never wrote one); on Windows the measurement now
  has its own file (`config/cards/asio/`). For the Linux session to decide: create the record, or store aside.
- Run 1 closed by the 5-minute idle watchdog (Done not pressed), run 2 by `/finish`; the engine restarted both times.

### 6c. The iTwo on Windows — same dev PC (2026-11-29, 17:07)

The Volt unplugged and a PreSonus AudioBox USB iTwo plugged in: golem found it **by itself** at start (driver
« AudioBox ASIO Driver », see `docs/gear-registry.md` §4) and switched the Golem Engine to it. Guided session from the
screen, cable out 2 → in 2, level −33.9 dBFS on input 2 (just in range), 48 kHz:

| Buffer | iTwo, measured | The driver declares | Volt, measured (§4) |
|---|---|---|---|
| 64 | **4.40 ms** (211 fr) | 4.38 | 6.69 |
| 128 | 6.73 ms (323 fr, uneven, not saved) | 6.71 | 9.02 |
| 256 | 11.40 ms (547 fr, uneven, not saved) | 11.38 | 13.69 |
| 512 | **20.73 ms** (995 fr) | 20.71 | 23.12 |

- **The PreSonus driver declares the truth** (within 0.02 ms); the Volt's driver declares ~2.3 ms short.
- **The iTwo is ~2.3 ms faster than the Volt at every buffer**: the Volt's undeclared share.
- **At 512 the round trip is shorter than two buffers** (20.73 < 21.33 ms): the "two buffers + card" split does not
  hold for this driver; only the total is meaningful.
- **Same as the iTwo on Linux** (§6b, another laptop): 256x2 = 11.6 ms there, 11.40 here.
- 128 and 256 came out uneven (spread > 2 frames): only 64 and 512 are stored
  (`config/cards/asio/AudioBox_ASIO_Driver.json`). After the session the top bar showed **20.7 ms `measured`** at 512.
- **Playable on this PC**: first reported crackle-free at **512** (20.7 ms) — **wrong**: 3-4 crackles every 2 minutes at
  512 too. Solved the same evening by running the engine on the cores the NVIDIA driver leaves alone (CPUs 2, 3, 10, 11:
  0 crackle in 2 min), now automatic (`docs/latency-windows.md`, last section). Originally: Below, the Windows
  scheduling stalls of this box (10–25 ms, measured by loopback the same day: core parking on the ASUS "Performance"
  plan; pinning the audio thread to a parked core gave 0 glitch at 256) are heard. For the article: the card would
  allow 4.4 ms; this Windows install does not.

## 7. What the screen shows now (both OSes)

- **Linux** (since 2026-11-28): the playback buffer actually opened + the card's measured share; "9.2 ms" measured,
  "~8.6 ms" estimated from the nearest measured setting, "≥ 5.3 ms" buffers only.
- **Windows** (this work): the cable figure at the open buffer when one exists for that size and rate, else what the
  driver (or REAPER) declares — i.e. ~2.3 ms short on the Volt. Source `measured` in the tooltips. Not when the driver
  imposes its own buffer.

## 8. The guided session on Windows — RESULTS (2026-11-29, ~12:55)

Run by the user from the screen (Settings ▸ Gear ▸ Soundcard ▸ Measure latency…), engine **REAPER**, buffer 256.
Read back from `GET /api/latency-check` and `GET /api/state`.

- **Stop**: REAPER stopped, the ASIO driver freed, the session reached `ready`; the driver then reported its real
  channels (2 in / 2 out).
- **Level step**: output 2 → inputs −69.3 / **−15.3 dBFS** (input 2): « Good level ».
- **Table** (backend `asio`, saved):

| Buffer | Round trip | Clean | The driver declares | Tool at 12:51 |
|---|---|---|---|---|
| 64 | 6.67 ms (320 frames) | yes | 4.33 | 6.69 (321) |
| 128 | 9.12 ms (438 frames) | **no — uneven, not saved** | 6.67 | 9.02 (433) |
| 256 | 13.67 ms (656 frames) | yes | 11.33 | 13.69 (657) |
| 512 | 22.92 ms (1100 frames) | yes | 20.67 | 23.12 (1110) |

- **128 came out uneven for the second time in four runs** (tool run 1 uneven, runs 2 and 3 clean at 433, screen run
  uneven). No other size was ever uneven. Not investigated.
- **512 differs by 10 frames (0.2 ms) between two opens** of the driver; 64 and 256 by one frame.
- **Restart**: the session stayed at `done` until the user pressed « Done — bring the sound back » (as designed: the
  watchdog would have restarted the engine after 5 minutes). REAPER restarted, sound back, 0 xrun.
- **Top bar after the restart**: **13.7 ms, source `measured`** (`audio_metrics`: 48000 Hz, buffer 256, driver
  « ASIO Universal Audio Volt »). Before: REAPER reported 12.2 ms; the driver alone declares 11.33 ms.
- **Bug found on the 1024 × 600 screenshot** and fixed the same day: the Mode page listed the Volt twice (§3, storage).
  After the fix the running bridge (old code, no `--reload`) fell back to REAPER's 12.2 ms until restarted.

### 8b. Under the Golem Engine (13:05–13:08)

Switched REAPER → Golem Engine through `POST /api/engine` (≈ 26 s, Jazz Box remounted), buffer 256. Before the
session the top bar already said **13.7 ms `measured`**: the Golem Engine's buffer (`.engine-status.json`) finds the
measurement taken with REAPER stopped — same driver, same size.

- **First run: nothing came back** (input 2 at −80.8 dBFS, input 1 −59.3): the cable had been unplugged in the meantime.
  The run was scripted through the API and went on to measure despite the bad level (the screen disables « Measure »
  in that case); four « no return » lines, **nothing saved**, the good figures kept. The session still stopped the
  engine (card free in 6 s) and restarted it.
- **Second run, cable back**: level −16.2 dBFS on input 2, all four sizes clean, saved:

| Buffer | Golem Engine session | REAPER session (12:55) | Tool (12:51) | The driver declares |
|---|---|---|---|---|
| 64 | 6.54 ms (314) | 6.67 (320) | 6.69 (321) | 4.33 |
| 128 | 8.90 ms (427) | 9.12 (438, uneven) | 9.02 (433) | 6.67 |
| 256 | 13.83 ms (664) | 13.67 (656) | 13.69 (657) | 11.33 |
| 512 | 23.15 ms (1111) | 22.92 (1100) | 23.12 (1110) | 20.67 |

- **Run-to-run, the same size varies by up to ~11 frames (0.23 ms)** between two openings of the driver, while the ten
  clicks of one run agree to the frame. Each opening of the ASIO stream lands on a slightly different offset. For the
  article: quote « about 9 ms at 128 », not 9.02.
- **Restart**: engine back, top bar **13.8 ms `measured`** (one 3 s tick said `driver` right after the restart: the
  engine status was not fresh yet when the latency was read). Cosmetic.
- **Xruns under the Golem Engine at 256 after the restart**: the engine counted 2 → 4 in 20 s, DSP peaks 79–84 % on
  Jazz Box (2026-11-25 after the GPU fix: 42 %). **The NVIDIA RTX 4070 is enabled again** in Device Manager
  (`Get-PnpDevice -Class Display`: Status OK) — on 2026-11-25 disabling it removed the 5.5 ms DPCs that made the engine
  crackle. Not a latency-measurement issue. **The user keeps the GPU enabled** (decision 2026-11-29): xruns under
  the Golem Engine at small buffers are expected on this box while it is on.

## 9. Pitfalls met (for the doc and the article)

- **The cable is not where you think**: the level step (test tone, peak on every input) is the first thing to run.
- **PortAudio loads every ASIO driver at import**: never import `sounddevice` in the bridge process, never while an
  engine holds a single-client driver.
- **`SD_ENABLE_ASIO=1` must be set before `import sounddevice`**, or the DLL without ASIO is loaded.
- **A driver that imposes its size**: PortAudio adapts silently by adding a buffer → ask the driver first.
- **One uneven run in five**: keep the spread check (≤ 2 frames) and re-run; never save an uneven figure.
- Windows-only test failures seen in the full suite, **unrelated to this work**: `test_card_guard::test_qui_tient_la_carte`
  (symlink → WinError 1314 without the privilege), `test_cpu_tuning::test_seuls_les_fils_temps_reel_du_moteur_sont_epingles`
  (`os.SCHED_OTHER` is Linux only; test from 2026-11-28), `test_release_tool::test_release_sh_refuse_sans_record_complet`
  (calls `python3`, absent on Windows: exit 9009). Full suite: 3534 passed, 3 failed, 229 skipped. ruff, check-syntax,
  JS tests: clean.

## 10. For the Linux session

1. Review `bridge/roundtrip_asio.py` and the diff of `latency_check.py` / `monitors.py`: the Linux branch must read as
   before. Run `pytest tests/test_latency_check.py tests/test_latency_asio.py tests/test_latency_roundtrip.py` on Linux.
2. The three Windows-only test failures (§9) are yours to guard or skip on win32 if wanted.
3. Article: §4–§6 hold the figures; §5 the story (the screen lied by 2.3 ms on Windows and by 6.5 ms on Linux, a GPU
   driver and the app's own animations were the crackles). The hardware comparison ("3 ms" quoted for hardware
   units) is not measured here: quote it as a claim, not as a figure of ours.
