# Round-trip latency measured with a cable — Windows (ASIO)

> **Status: CODED 2026-11-29, measured with a cable by the tool (Volt, §Measured); the guided session not yet run.** The Windows side of the cable measurement in
> [`low-latency-linux.md`](low-latency-linux.md) §4. The Linux path (`bridge/roundtrip.py`, ALSA) is unchanged. macOS got the
> same decisions over Core Audio on 2026-11-29, coded blind (`bridge/roundtrip_coreaudio.py`; the differences are in
> [`platforms.md`](platforms.md) §4 and its first-Mac checklist §8).

## What it is

The same measurement as on Linux: a jack cable from one output of the card to one of its inputs, short sweeps played
every 0.5 s, the delay between what is written and what comes back is the round trip an engine at that buffer makes
you hear. Same entry points:

- Settings ▸ Gear ▸ Soundcard ▸ **Measure latency…** (admin). The button now shows on Windows when the card is ASIO.
- `tools\check-roundtrip.py` (`golem stop` first; `--out 1 --in 2`; `--card "<ASIO driver name>"`).

The guided session (`bridge/latency_check.py`) is the same one: it stops the engine, measures, and always restarts it.

## Decisions

| Decision | Why |
|---|---|
| **ASIO through PortAudio**, the `sounddevice` wheel (`sounddevice==0.5.6; sys_platform == "win32"` in `bridge/requirements.txt`; it brings `cffi` and `pycparser`) | The wheel ships a PortAudio DLL built with ASIO (`SD_ENABLE_ASIO=1`). It is the same layer the Golem Engine uses on Windows, so the figure is the engine's. Already used by hand on this box on 2026-11-25 (Volt: 9.0 ms at 128). A hand-written ctypes ASIO host was rejected: COM, vtables and callbacks, hundreds of fragile lines |
| **Always in a separate process** (`python -m bridge.roundtrip_asio '<json>'`) | Loading PortAudio loads every ASIO driver of the machine; a driver that crashes must not take the bridge with it. Same rule as `bridge/asio_probe.py` |
| **Settings are buffer sizes only, written `128x2`** | ASIO is always double-buffered: no periods. The key stays the one `config/cards/<card>.json` `roundtrip` already uses; anything other than `x2` is refused |
| **A size the driver does not open is never measured** | Asked for a size it refuses, PortAudio adapts by adding a buffer, and the figure would be stored under the wrong size. The driver is asked first (`PaAsio_GetAvailableBufferSizes`, same rule as `asio_probe.sizes`); a refused size is an error line naming what the driver offers |
| **The card is the ASIO driver golem uses** (`reaper.ini` `asio_driver_name`) | It is the card id on Windows (`cards.connected`) |
| **Stored in `config/cards/asio/<driver>.json`, not in `config/cards/<id>.json`** | `config/cards/*.json` is the card **registry** (`cards.registry`), which feeds the card choice of the modes. The first version created a record there and the modes showed the Volt twice (« Universal Audio Volt » next to « asio:Universal Audio Volt », 2026-11-29). The subfolder stays local state (gitignored, backed up with `config/cards/`), and the registry reads only the first level. Read by `roundtrip_asio.profile` |
| **The card must be free** | Most ASIO drivers are single-client. REAPER or the Golem Engine running → refused (`roundtrip_asio.held`) |

## What the screen shows

`monitors._read_latency_ms`: when the open buffer (REAPER's `BSIZE`, or the Golem Engine's buffer) has a cable
measurement at that sample rate, it is shown instead of what the driver declares (the driver leaves out the
converters: ~2.2 ms short on the Volt). Never when the driver imposes its own buffer (`driver_override`). The source
reads `measured` in `audio_metrics` and in the tooltips. The table of the guided session adds a "Driver says" column:
the gap is what no software declares.

## Measured (2026-11-29, Windows dev box)

`tools\check-roundtrip.py --out 2 --in 2`, UA Volt 276, ASIO driver « Universal Audio Volt » (safe mode off), 48 kHz,
10 clicks per size, all on the same frame (except the first 128 run: spread 6 frames, not saved; two re-runs gave 433
both times):

| Buffer | Round trip | Of which two buffers | Of which the card | The driver declares |
|---|---|---|---|---|
| 32 | 5.90 ms | 1.33 | 4.56 | 3.67 |
| 64 | 6.69 ms | 2.67 | 4.02 | 4.33 |
| 128 | 9.02 ms | 5.33 | 3.69 | 6.67 |
| 256 | 13.69 ms | 10.67 | 3.02 | 11.33 |
| 512 | 23.12 ms | 21.33 | 1.79 | 20.67 |

- **Same figures as the hand measurement of 2026-11-25** (sounddevice script: 64 → 6.7, 128 → 9.0, 256 → 13.5,
  512 → 22.9 ms).
- **The driver declares 2.2–2.5 ms short** at every size up to 256: the converters it leaves out.
- **The "card" share shrinks as the buffer grows** (4.6 ms at 32, 1.8 at 512), unlike on Linux: the split assumes
  exactly two buffers, and on this driver the remainder is not constant (cause not measured). The round trip is the
  figure; the split is indicative.
- Output 1 → input 2 gave nothing back (−68 dBFS): the cable was on output 2. The level step of the guided session is
  what finds this.

## To do

1. Run the guided session from the screen, under REAPER and under the Golem Engine: it stops and restarts the engine
   cleanly; the top bar then shows the measured figure (source `measured`).

## Crackles: the engine on the cores the drivers leave alone (CODED 2026-11-29)

On the dev laptop (i9-13900H, ROG Zephyrus M16, NVIDIA RTX 4070 enabled by the user's choice), crackles at 512 under
both engines, while the card, USB and ASIO driver were cleared by a loopback test (0 glitch once the audio thread ran on
a quiet core). LatencyMon: `nvlddmkm.sys` 610.62 holds a core up to **5.35 ms** in DPC, always the same cores (0, 4, 6,
8); CPUs 1-3 and 9-11 are nearly clean. The Golem Engine restricted to CPUs 2, 3, 10, 11: **0 crackle in 2 min** (3-4
before). Tried and worse: every core but 4-7 (CPU 8 is DPC-heavy, E-cores slow); core parking disabled (5 to 10 times
more dropouts — reverted).

`bridge/win_cores.py`, called by `cpu_tuning.tick` on Windows, without admin rights:

- topology from `GetLogicalProcessorInformationEx` (physical cores, efficiency class: P-cores on a hybrid CPU);
- DPC + interrupt time per CPU **cumulated since Windows started** (`NtQuerySystemInformation`, language-independent):
  a few seconds' sample misses a spike every 15 s, the cumulative does not;
- the **2 fast physical cores** with the least of it, both logical threads each — never all fast cores;
- `SetProcessAffinityMask` on the engine process, re-applied to each new engine process.

**One choice per Windows start**, kept in `config/perf.json` `win_audio_cores` with the boot time: the audio driver's own
DPC follows the engine, so cores it played on would "load" and be fled at the next golem start. Settings in
`config/perf.json`: `pin_audio_threads: false` turns it off; `audio_cpus: [2, 3, 10, 11]` imposes the CPUs. Health's
"Performance mode" line names the cores. Not done: a re-choice when the engine's late cycles come back (next start only).

