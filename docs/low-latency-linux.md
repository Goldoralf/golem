# Lower latency on Linux — what golem sets, what the system needs

> **Status: CODED, not proven** (2026-11-28). Asked by the maintainer: "the lowest latency possible". Two settings golem
> applies itself are coded and running; their gain is **not measured yet** (§3). The system settings (§2) have a script,
> applied on the dev laptop and waiting for a reboot. A dedicated OS for the flight-case rack is out of scope here.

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

## 4. Next

1. After the reboot: `--status`, then the same `cyclictest`.
2. Buffer 64 then 32, two periods instead of three, xruns while playing.
3. A loopback round-trip measurement (`tools/check-roundtrip.py`, to write): the number on screen counts two periods,
   not the converters, the USB driver's margin or a third period.
4. If §2 pays: the installer step, Health, the uninstaller — and keep or drop §1 on what is measured.
