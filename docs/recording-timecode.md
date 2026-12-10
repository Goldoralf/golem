# Recording timecode — syncing a take with a video

> **Status: CODED 2026-12-07** — both engines. Measured on the Golem Engine (Linux, AudioBox iTwo, 48 kHz; Windows 2026-12-10, §4) and on an
> isolated REAPER bench (dummy audio). Not yet checked against a real video (a clap filmed by a phone): see §5.

A take filmed by a phone during a gig should drop onto the video's timeline without listening for a clap. Phones stamp
their video with the network time; golem stamps every WAV of a take with the instant of its **first sample**, taken
from the PC's clock, to the millisecond. If both clocks follow the network, the two line up within a few ms.

## 1. What a take carries

| Where | What |
|---|---|
| each `.wav` — BWF `bext` chunk | `TimeReference` = samples since **local** midnight at the first sample; `OriginationDate` / `OriginationTime`. What Reaper, Resolve, Premiere, Final Cut read as the clip's timecode. |
| `take.json` `started_epoch_ms` | the first sample, ms since 1970 (UTC) |
| `take.json` `time_source` | `engine` (to the ms, from the engine) · `seconds` (an older engine: the start second only) |
| `take.json` `clock` | `{synced, via}` — was the PC's clock network-synchronized (`timedatectl` on Linux, `w32tm` on Windows, `sntp` on macOS); `synced: null` = cannot tell |
| `take.json` `songs[]` | the timed setlist: `{title, slug, line, start_s, end_s}` per song, from the marks |
| `take.json` `marks[].t` | the mark's wall-clock instant; `sec` is recomputed from the first sample when the take stops |

`started_at` stays what it always was: the room's wall clock, to the second.

## 2. How the first sample is timed

Both engines run the same calculation (`golem_perfrec.lua` under REAPER, `golem_watch.lua` in the Golem Engine):

1. **Calibrate.** `os.time()` gives the wall clock to the second; the engine's precise clock (`time_precise`,
   `monotonic_time`) has no time of day. At each second edge the loop sees, `os.time() - precise` is the offset
   between them — never too large, slightly too small by however late the tick came after the edge. The largest of
   the last 64 edges (one minute) is kept: within a few ms after a minute. A jump of the PC's clock empties the window.
2. **Pair.** Half a second after the transport rolls, one tick records `(precise time, transport position)`.
3. **Origin.** When the take stops, the earliest item / region position is the first sample;
   `first = pair.time + offset − (pair.position − origin) / rate`.
4. The engine publishes it as `started_epoch_ms` in `presets/.perf.json` (on the Golem Engine, through the assembler
   `bridge/engine/take_finalize.py`); the bridge (`bridge/take_clock.py`) stamps the `bext` and writes `take.json`.

A value more than 5 s from `started_at` is discarded (`time_source: seconds`).

## 3. The `bext` chunk

REAPER writes one; the bridge rewrites its date, time and `TimeReference` in place. The Golem Engine's ffmpeg assembly
now writes an empty one (`-write_bext 1`) that the bridge fills. A WAV without one (a single mono segment moved as is)
gets one inserted before its data: the file is copied once, then renamed over the original (`take_clock._insert_bext`).
A file over 4 GB (RF64) or a MIDI file is never touched.

## 4. Measured (2026-12-07)

Golem Engine, three takes, the bridge's clock read with Python on the same monotonic clock:

- calibration offset 1.2 ms below the true one after 64 edges;
- last sample 4 ms after the engine read the stop command, both takes — the position→time mapping holds end to end;
- first sample 0.5–0.65 s after the start command (locate, arm, roll);
- `bext` identical on every WAV of a take (Mix, Input, DI, Drums).

Right after the engine starts, the calibration has only a few edges: still within the tick (30 ms), better after a
minute.

**Windows (2026-12-10)**, Golem Engine 9.9-g11, AudioBox iTwo, 48 kHz, a 12 s take: `time_source: engine`,
`started_epoch_ms` and the `bext` `TimeReference` agree to the millisecond on all four WAVs (Mix, Input, DI, Drums).
`clock` came back `{synced: null, via: null}` on a PC that `w32tm` reported synchronized: on a French Windows `w32tm`
writes in the console code page (cp850), the bridge reads in UTF-8 (`PYTHONUTF8`), and the decode failed in
`subprocess`'s reader thread. `take_clock._run` now decodes with `errors="replace"` (the source names it looks for are
ASCII): `{synced: true, via: "w32tm"}` on the same PC.

## 5. Still open

- **A real video**: film a clap with a phone while recording; the clap must fall on the same instant on both
  timelines. Not done.
- The engine-side change ships in Golem Engine 9.9-g11 (pinned on Linux and Windows); a rack on an older engine gets
  `time_source: seconds`.
- The UI does not show `clock.synced` yet.
