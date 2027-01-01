# Lower latency on Linux — what golem sets, what the system needs

> **Status: CODED, measured on the dev laptop** (2026-11-28). Asked by the maintainer: "the lowest latency possible".
> §1 and §2 are applied and **gave no measured gain** (§3). The round trip was then measured with a loopback cable (§4):
> the screen said 2.7 ms where the cable said 9.2 ms; the rack now runs **96 × 2 periods = 8.6 ms**, measured. A
> dedicated OS for the flight-case rack is out of scope here.

## 1. What golem sets itself (`bridge/cpu_tuning.py`)

Both follow golem's performance mode (`routes_system.wants_boost`: golem running, on mains, automatic on) and are
released with it. Checked every 3 s by `monitors`; state in `GET /api/perf-mode` (`cpu`).

| Setting | What | Why | Off switch (`config/perf.json`) |
|---|---|---|---|
| **Cores stay awake** | The bridge keeps `/dev/cpu_dma_latency` open with **20 µs**: no core sleeps in a state slower to wake (C1 allowed, C2 and deeper forbidden) | On the dev laptop (i9-13900H) C3 takes **1048 µs** to wake: a third of a 128-sample period, almost all of a 64 | `"keep_cores_awake": false`; value `"wake_latency_us"` |
| **Audio threads on the right cores** | The engine's real-time threads (SCHED_FIFO / RR: REAPER's and Ardour's) pinned to **one logical CPU per physical core**, P-cores only on a hybrid CPU | Nothing kept an audio thread off an E-core, or two of them off one physical core | `"pin_audio_threads": false` |

`/dev/cpu_dma_latency` belongs to root: `provision/setup-perf-sudo.sh` adds a udev rule that opens it to the `audio`
group (`/etc/udev/rules.d/60-golem-cpu-dma-latency.rules`). Without it, golem says so once and carries on.

## 2. What the system needs (`provision/setup-lowlatency.sh`)

Boot options golem cannot set at run time:

- `threadirqs`: every hardware interrupt becomes a thread that can be ranked against the audio threads;
- `preempt=full` (only on a `PREEMPT_DYNAMIC` kernel; Ubuntu's generic kernel runs `lazy`);
- `rtirq-init`: sound and USB interrupt threads at a high real-time priority (above the engine's, 80).

The script never edits `/etc/default/grub`: a separate `/etc/default/grub.d/60-golem-lowlatency.cfg` **adds** the
options; the configuration is generated into a root-owned temporary folder and checked before `update-grub`.
`--dry-run` (default), `--apply`, `--remove`, `--status`. Debian / Ubuntu / Mint only; elsewhere it says so and exits.
Everything goes to the install receipt. **Not yet**: an optional step in the installer, a Health check (options set
but not active = "reboot pending"), and the uninstaller running `update-grub` when it removes the file.

## 3. Measured so far (dev laptop, 2026-11-28)

`cyclictest -m -S -p 90 -i 1000 -D 60 -q --laptop` (one real-time thread per CPU at priority 90 — above the engine's
threads, ≤ 80, so the spikes are the system's, not the audio work), rig running on the Golem Engine at 128 samples:

| | Average | Worst spikes |
|---|---|---|
| Before | 3–20 µs | 45–**297 µs** |
| Cores awake + threads pinned | 2–32 µs | 53–**334 µs** |

**No gain measured** from §1 on this machine: its spikes come from elsewhere (interrupts, non-preemptible kernel paths),
which is what §2 targets. The engine's DSP load stayed 51–77 % with the threads pinned (not a controlled comparison).

After the reboot with `threadirqs preempt=full` and rtirq: same `cyclictest`, spikes 55–**334 µs** — no gain. With
`cyclictest` holding `/dev/cpu_dma_latency` at 0 the spikes stay above 200 µs on most cores: not C-states. Likely
firmware (SMI) or the GPU, not proven (`hwlatdetect` needs root). Under the 667 µs of a 32-sample period anyway.

## 4. Round trip, measured with a cable (`tools/check-roundtrip.py`)

The number that compares with a hardware unit's "3 ms": jack in → jack out. A cable from the card's output 2 to its
input 2, the card opened in raw ALSA the way REAPER and the Golem Engine run it (capture and playback linked, one period
read then one written per cycle). `jack_iodelay` does not fit: JACK2's default asynchronous mode adds a period neither
engine adds, and in synchronous mode (`-S`) its client did not run.

Volt 276 (USB, `snd_usb_audio lowlatency=Y`), 48 kHz, 10 clicks per setting, all on the same frame:

| Buffer × periods | Round trip | Of which the playback buffer | Of which the card (USB + converters) |
|---|---|---|---|
| 256 × 3 | 19.33 ms | 16.00 | 3.33 |
| 256 × 2 | 14.00 ms | 10.67 | 3.33 |
| 192 × 3 | 15.46 ms | 12.00 | 3.46 |
| 192 × 2 | 11.33 ms | 8.00 | 3.33 |
| 128 × 3 | 11.19 ms | 8.00 | 3.19 |
| 128 × 2 | 9.42 ms | 5.33 | 4.08 |
| 96 × 3 | 10.48 ms | 6.00 | 4.48 |
| **96 × 2** | **8.58 ms** | 4.00 | 4.58 |
| 64 × 3 | 9.21 ms | 4.00 | 5.21 |
| 64 × 2, 32 × 3 | xrun | | |

- **Round trip = the whole playback buffer + the card.** The old screen figure (two periods) left out the third period
  and the card: 2.7 ms shown for 9.2 ms measured at 64 × 3.
- **One period fewer is worth as much as a buffer halved**: 64 × 3 ≈ 128 × 2.
- **The card's share grows as the period shrinks** (3.3 ms at 192, 5.2 ms at 64): going below 96 buys little.
- **The card's share cannot be tuned from Linux**: `snd_usb_audio` has no latency knob left besides `lowlatency`, already
  on. It is the interface's converters, USB packets and firmware; another interface is the only lever.

Played on the rack (Eight-String Nu, Golem Engine): 96 × 2 and 64 × 3 hold (0 xrun in 2 min 30, DSP ~50 %); 64 × 2 and
32 × 3 fall apart (50–100 xruns a second). The engine's period count is `periods` in `config/golem-engine.json` (read at
start, default 3: the iTwo needs it). On screen since 2027-01-01: Settings ▸ System ▸ Dashboard, **×2 faster / ×3 safer**
(`POST /api/audio-periods`, restarts the engine, refused during a take). The choice belongs to the card it was made on
(`periods_card`): with another card the engine restarts in ×3. The XR18 plays 96 × 2 = 10.0 ms measured, 4 of golem and 6
of the card, 0 dropout in six minutes of playing.

**Measuring it from the screen**: Settings ▸ Gear ▸ Soundcard ▸ **Measure latency…** (Linux, Windows in ASIO:
[`latency-windows.md`](latency-windows.md), and macOS in Core Audio, coded blind: [`platforms.md`](platforms.md) §4; admin). A guided
session (`bridge/latency_check.py`, routes `/api/latency-check…`): the cable and the card's settings, then a test tone
to find the looped input and set its gain, then the measurement, then the table. The session **stops the engine** for
about a minute — refused during a take — and **always restarts it**: Done, Cancel, an error, leaving the screen, or five
minutes without a gesture. While it runs, the monitor neither restarts the engine nor reopens the card (Health says
"measuring the latency"). The measurement itself is `bridge/roundtrip.py`, shared with `tools/check-roundtrip.py`; it
opens the card at the channel count it imposes (2 on a Volt, 18 on an XR18). It opens S32_LE, or S24_3LE for a
card that takes nothing else (the XR18).

**XR18 on the dedicated rack (2027-01-01, MAIN L to input 3, output 17, realtime priority, engine stopped)**: the card alone
costs about 6 ms, whatever the buffer. 32x3 7.6 ms, 48x3 9.0, 96x2 10.0, 64x3 10.5, 128x2 11.4, 96x3 12.5, 128x3 14.0, 256x2
17.2, 256x3 22.2. 32x2 and 64x2 broke up (xrun). Six seconds per setting, without golem's own load: a clean row is not proof
that a preset plays without a crackle there.

**What the screen shows now** (`monitors.latency_from_hw`): the playback buffer actually opened (`hw_params`) + the
card's measured share, from `config/cards/<card>.json` `roundtrip` (local, written by the tool). "9.2 ms" = this exact
setting was measured; "~8.6 ms" = estimated from the nearest measured setting (the larger share on a tie); "≥ 5.3 ms" =
nothing measured on this card, buffers only.

## 5. Next

1. If another interface is tried: the same tool, the same table.
2. The installer step for §2 is not worth it on this evidence; keep or drop §1 likewise.

Health during the 64 × 2 run: "Sound card" stayed green (the stream ran), "Dropouts" went red and opened the
"Audio dropouts" incident 8 s after the first xruns, with a larger buffer as the fix — as designed.
