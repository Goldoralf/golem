# Windows test of the output stage — handoff note (2026-11-28)

> **Status: RESULTS IN (Windows, 2026-11-29)** — written on the Linux dev box for the agent session that opens on the Windows dev box (golem_3,
> the same PC in dual boot). The agent runs the checks below with the user, **fills in the "Results" section at the end
> of this file** (and nothing else), and the Linux session reads it back to decide. Delete this file once its conclusion
> is copied into `docs/output-stage.md` §13 or the release record.

## What to test

The **output stage** ([output-stage.md](output-stage.md), CODED 2026-11-28, commits golem `e332fdaf` and golem-engine
`384dcb151c`). Until now every source went straight to the card. Now, per stereo output pair:

- a **bus** with a room EQ (off), a comp (off) and a **limiter that is always on** (gfx-limiter, no lookahead, −1 dBFS);
- a **reverb** and a **delay** return, fed by a send from each strip (the click never sends);
- the mix **take** gets its own limiter (takes are 24-bit integer: a sum over 0 dBFS clips in the file);
- on screen, a **rack bar under the strips** of the /live mixer, a sheet per unit with factory presets and your own,
  and a Mix / Reverb sends / Delay sends switch in the mixer header.

Everything was proven on Linux with tests and the engine bench (dummy card). **Nothing has been heard on a real rig
yet, on any OS.** This is the first time it plays on Windows.

| Engine | Track / route names | Code |
|---|---|---|
| REAPER | `golem Out 1-2` (bus), `golem Reverb 1-2`, `golem Delay 1-2`; limiter last on `Recording` | `reaper/Scripts/golem_outstage.lua`, `reaper/Effects/golem_bus.jsfx` |
| Golem Engine | `golem:out:1-2`, `golem:aux:reverb:1-2`, `golem:aux:delay:1-2`, `golem:limit:rec` | golem-engine `golem/engine/golem_outstage.lua`, `golem/engine/scripts/golem_bus.lua` |

## First

```
cd <golem>
git pull
git log --oneline -3
```

It must show `e332fdaf` (or later). Then **restart golem** (`golem desktop`): the bridge runs the new code, and the
launcher copies `reaper\Scripts` and `reaper\Effects` into REAPER's resource folder at every start — that is how
`golem_bus.jsfx` and `golem_outstage.lua` reach REAPER. In `cmd`, set Python variables as `set "PYTHONUTF8=1"& python …`.

**Expect a change on the first recall**: the bridge writes `presets\.output-stage.json` at start, and the next recall
takes every source through the bus. That is the feature, not a fault.

**Nobody plays during check 9 (it stops and starts engines).**

## The checks, in this order (REAPER first)

| # | What | How | Pass when |
|---|---|---|---|
| 1 | Files in place | After the restart: `presets\.output-stage.json` exists; `%APPDATA%\REAPER\Effects\golem\golem_bus.jsfx` exists | Both exist |
| 2 | The stage is built | Recall a factory guitar patch. Read the end of `presets\.golem-rig.log`: lines `étage de sortie : …` | Lines `+ … GoleM FX EQ`, `Comp`, `Limiter` (`__os_eq`, `__os_comp`, `__os_lim`), `golem_bus` twice, `Reverb`, `Delay`, and `« Sandbox #Input … » -> « golem Out 1-2 »`. **No** `⚠ … introuvable` and **no** `repli golem_safety` (that would mean REAPER does not find a golem-fx VST3 by its name — on Windows REAPER may append ` (mono)`; copy the exact lines) |
| 3 | Routing | `tools\check-routing.py` (bridge and REAPER running, read-only) | Exits OK; section 5 checks the **bus** `golem Out 1-2` for the hardware out. Copy any failing line |
| 4 | It plays, nothing added | Play the guitar; start the click. Note the latency shown in the top bar **before** the pull (from memory or a screenshot) and now | Sound with no crackle; click heard. The latency number has not moved (budget: no added latency on the dry path) |
| 5 | The screen | /live ▸ mixer. Screenshot at 1024×600 (the golem window as is) | The rack bar is under the strips: Room EQ, Comp, Limit (lit), Reverb, Delay, then Dim −20 / Mono / Mute all. No page scroll |
| 6 | Reverb and sends | Tap Reverb ▸ preset **Hall** ▸ On. Then « Reverb sends on the faders › », raise the guitar's send | The reverb is heard on the guitar; the faders turn purple; the Click strip says « stays dry ». Turn it Off again: the reverb stops (its tail may ring out) |
| 7 | The momentary buttons | Dim −20, Mono, Mute all, each on then off | Dim: about 20 dB quieter. Mono: the image collapses to the centre. Mute all: silence. Each off: back as before. Restart golem: none of them stays on |
| 8 | The limiter and its warning | Click strip to **+10 dB** (drag the fader up), play loud | The rack LEDs light; the header may say « ⚠ Limiter working often — lower the trims ». `presets\.bus.json` updates (its `t` moves) and shows `gr` > 0 while it limits. Nothing distorts harshly |
| 9 | A take | Rec block / foot: record a **mix** take of ~20 s with the reverb on and the click at +10 | The file in `recordings\` contains the reverb. If `ffmpeg` is on the box: `ffmpeg -i <file> -af volumedetect -f null -` → `max_volume` ≤ −1.0 dB. The click is **not** in the take (it never is) |
| 10 | CPU | Settings ▸ System (or the top bar's DSP figure): note it with Reverb and Delay **off**, then both **on** | Note both numbers; no crackle with both on |

## Then the Golem Engine (only if this box runs it)

Find which engine build golem would use: Settings ▸ About ▸ Golem Engine, or `GET http://localhost:8770/api/system/golem-engine`
(`dev: true` = a dev tree, with the date its binary was built). The bridge takes, in order, `GOLEM_ENGINE_DIR`, a dev tree
`~\golem-engine`, then the installed package.

- **If it is a dev tree** (`~\golem-engine` with a `build\`): `git pull` there too (must show `384dcb151c`). The
  watcher is Lua: no rebuild needed.
- **If it is an installed package only**: it does not have the output stage (no engine release yet). Mark 11–13
  `NOT RUN` and say so — **do not copy files into the package by hand**.

| # | What | How | Pass when |
|---|---|---|---|
| 11 | Bench, dummy card | From `<golem>`: `set "PYTHONUTF8=1"& .venv\Scripts\python tools\check-engine-ardour.py --only rig,outstage` | Ends with `OK`. Copy any `FAIL` line in full |
| 12 | Switch the rack | Settings ▸ Audio Engine ▸ Golem Engine. Then read `presets\.watch.log` | Lines `étage de sortie : route créée « golem:out:1-2 »`, `… golem:limit:rec`, `N sortie(s) reprise(s) par le bus`, `posé au démarrage`, and **`carte : 2 entrée(s), 2 sortie(s) physiques`**. On Linux one restart opened the card **capture only** (`0 sortie(s)`, the rig silent; a second restart fixed it, cause unknown): if you see `0 sortie(s)`, say so, restart the engine once, and note whether it comes back |
| 13 | Plays under the Golem Engine | Checks 4, 6, 8 and 9 again | Same as under REAPER. Then switch back to **REAPER** |

## If something fails

- Copy the exact log lines (`presets\.golem-rig.log` for REAPER, `presets\.watch.log` for the Golem Engine) and the
  content of `presets\.bus.json` and `presets\.output-stage.json` if relevant.
- **Silence under REAPER**: run `tools\check-silence.py` **before** restarting anything, then copy its verdict.
- To get the old routing back right away: delete `presets\.output-stage.json`, restart golem, recall the patch — the
  sources go straight to the card again (REAPER). Say that you did it.
- **Do not fix code here.** Describe what you saw; the Linux session decides.

---

## Results

> Filled in by the Windows agent. One of `PASS`, `FAIL`, `NOT RUN` per check, then what was seen (versions, log lines,
> what the screen said, what the user heard). Short and factual: no "I think".

- Date and time (local): 2026-11-29, 13:20–14:15
- golem commit on this box (`git log -1 --oneline`): `642646c1` (contains `e332fdaf`)
- Golem Engine build used (dev tree and commit, or installed package version): checks 1–10 under REAPER; for 11–13 a **test tree** `~\golem-engine` = a copy of the installed package 9.9-g8 (binaries untouched) + the Lua of golem-engine `origin/main` `8634358fc` (contains `384dcb151`): `golem_outstage.lua`, `golem_watch.lua`, `scripts/golem_bus.lua` — the only files `4061ba79f..8634358fc` (g8 → main) change, all Lua. The installed package in `~\opt` was not modified. Marker file `~\golem-engine\TEST-TREE.txt`
- Card and buffer: UA Volt 276, ASIO « Universal Audio Volt » (safe mode off), 48 kHz, 256

| # | Result | What was seen |
|---|---|---|
| 1 | PASS | `presets\.output-stage.json` exists (written by the bridge at start); `%APPDATA%\REAPER\Effects\golem\golem_bus.jsfx` and `Scripts\golem\golem_outstage.lua` present (copied 11:52) |
| 2 | PASS (seen by FX listing, not by the log) | The recall after the engine switch printed only `étage de sortie : « Sandbox #Input 2 » -> « golem Out 1-2 »`: the guitar track was `REUSE (sig identique)` and the stage tracks already existed, so the `+ …` creation lines were not in this (overwritten) log. Read instead with `fxparams` (read-only): **golem Out 1-2** = `__os_eq` (bypassed), `__os_comp` (bypassed), `__os_pre` (golem_bus, role Pre), `__os_lim` (active: **GoleM FX Limiter**, Threshold −1.00, Release 80, Lookahead Off, Style Clean), `__os_post` (active); **golem Reverb 1-2** = `__os_reverb` (bypassed); **golem Delay 1-2** = `__os_delay` (bypassed); **Recording** = `__os_reclim` (active). `.output-stage.json`: limiter `VST3: GoleM FX Limiter (GoleM)` — **no `golem_safety` fallback**. All stage FX `pdc=0`, pins 2 in / 2 out (no ` (mono)` problem) |
| 3 | PASS | `tools\check-routing.py`: « les sends portent ce qu'ils doivent ». Section 5: `golem Out 1-2` has a HWOUT, on a channel that exists (stereo base 1, card 2 outputs). Tool display bug (not a routing fault): `check()` prints the failure detail even on success — the line reads « ✓ … au moins une sortie hardware (HWOUT) — aucune — la piste est muette aux baffles » |
| 4 | PASS for latency · crackles present, not caused by the stage | No added latency: every stage FX reports `pdc=0`. The top bar moved from 12.2 ms (REAPER's declared figure) to 13.8 ms, but only because the cable measurement now replaces the declared figure (`docs/latency-windows.md`), not because of the stage. **Crackles heard from the start of the session**, with reverb/delay off as well as on (user: « ça craque depuis le début », « ce n'est pas dû à la reverb ou au delay »). REAPER `AUDIO_XRUN_TIME = 0`, bridge xruns 0 throughout. Context: the NVIDIA RTX 4070 is enabled again (the user keeps it on); the guitar's rechargeable battery was found flat earlier in the same session (no sound until replaced). Click heard (used in check 8) |
| 5 | PASS | Screenshot 1024 × 600 (headless Chrome, writes to `/api/` blocked, none attempted): rack bar under the strips — ROOM EQ off, COMP off, **LIMIT lit (−1 dB, GR 0.0)**, REVERB off, DELAY off, then DIM −20 / MONO / MUTE ALL; header switch Mix / Reverb sends / Delay sends; no page scroll (600/600), no console error |
| 6 | PASS | First attempt confused the patch's reverb stomp (SW6) with the stage reverb: no `POST /api/mixer/rack` in the log, `__os_reverb` still bypassed — worth a UI note (two « reverb » switches). Then REVERB ▸ Hall ▸ On: `__os_reverb` active (Hall, decay 2.40 s, size 35), return −10 dB, sends −12 dB. User: reverb heard, faders purple, Click « stays dry ». Off: « ça coupe bien », `__os_reverb` bypassed again |
| 7 | PASS | User: Dim, Mono, Mute all each on then off, as expected. After: `.output-stage.json` `dim: false`, `mono: false`; `__os_pre` Mono (momentary) = Off |
| 8 | PASS | Click alone at +10 did not reach the threshold (bus peak −1.5 dBFS, GR 0: correct). Guitar +10 and Click +10, played loud: `.bus.json` `gr` up to **5.00 dB**, `busy` 0.68, `warn: true`; bus peak capped at **−1.0 dBFS**. User: LEDs lit, « Limiter working often » shown, no harsh distortion. Two snags on the way: the first « click at +10 » never reached the bridge (no `POST /api/mixer`), and the click was off (`click.on: false`) |
| 9 | PASS | Three takes (mode `tracks_di`, Mix.wav 24-bit): `perf-20261129-140637` (faders 0, reverb on): Mix = guitar track × 1.00 + a residual **23 dB below**, **L/R decorrelated (−0.12)** = the stereo reverb (send −12 + return −10). `perf-20261129-140800` (user's, **click on at +10**) and `-140849` (guitar +10): `ffmpeg volumedetect` **max_volume = −1.0 dB** on Mix.wav (guitar track −6.8 / −5.4 dBFS: without the take limiter the mix would exceed 0 dBFS). **Click not in the take**: a fold at the click period (375 ms) shows no salience in Mix (1.3), same as the guitar track (1.3) and a control period (1.3) |
| 10 | PASS (no cost measured) | REAPER process CPU over 5 s (`TotalProcessorTime`): reverb and delay off 30–36 % of one core; reverb on ~29 %; both on 30 %. No difference above the measurement noise. Crackles: see check 4 — present before and independent of the aux |
| 11 | PASS | `tools\check-engine-ardour.py --engine-dir ~\golem-engine --only rig,outstage` (rack on REAPER meanwhile) ends `OK`, no FAIL. Outstage section: bus 1-2 = GoleM FX EQ, GoleM FX Comp, golem Bus, GoleM FX Limiter, golem Bus; limiter on, EQ/comp off; bus → playback 1-2; the lane enters the bus; reverb/delay returns muted and off, fed post-fader at −12/−18; the click never sends; limiter measured 5.40 dB of reduction; take limiter caps the file; Hall on at −10; Dim −20; second recall doubles nothing; removing the pair gives the lane back to the card. Nothing written to the rack's `recordings/` |
| 12 | PASS | After a golem restart (the bridge resolves the engine folder at start), the engine runs `C:\Users\<user>\golem-engine\build\luasession\ardour9-lua.exe …\golem_watch.lua`. `presets\.watch.log` 14:19:30: `étage de sortie : route créée « golem:out:1-2 »`, `… « golem:aux:reverb:1-2 »`, `… « golem:aux:delay:1-2 »`, `… « golem:limit:rec »`, `18 sortie(s) reprise(s) par le bus`, `posé au démarrage`, **`carte : 2 entrée(s), 2 sortie(s) physiques`** (no `0 sortie(s)`). Jazz Box recalled, 11 blocks |
| 13 | PASS (reverb in the take not re-proven) | Check 4: sound OK (user: « c ok »). Check 6: reverb heard, off cuts it (user). Check 8: guitar and click at +10, played loud: `.bus.json` `gr_max` 1.06 → **1.45 dB**, `busy` 0.05 (this engine's `.bus.json` also carries `pre_db`/`post_db`). Check 9: take `perf-20261129-150035` (32-bit float WAV, 21.9 s, click on at +10): Mix.wav max **−1.0 dB**; click not in the take (fold at 375 ms: Mix 1.5, guitar track 1.5, control 410 ms 1.6). The mixer reverb was off during this take (turned off in check 6), so the reverb-in-take part rests on check 11's bench. Engine xruns during 13: the engine counter went 735 → 736 in 12 s, DSP peaks 83–89 % (NVIDIA GPU enabled, see check 4) |

**Also found during the run (for the Linux session):**

- **Test tree left in place** for now: `~\golem-engine` makes the bridge run the engine with the output stage (it wins over `~\opt`). Remove it (`rm -r ~/golem-engine`, then restart golem) once a Golem Engine release carries the stage, or if the user asks.

- `reaper/Scripts/golem_apply.lua` `peaks_dump`: `Track_GetPeakHoldDB` is multiplied by **20**; REAPER returns dB × 0.01, so it should be × 100 (a silent track reads « −30 » = −1.5 × 20, i.e. −150 dB). It misled the limiter reading once (a bus at −1.5 dBFS read as « −0.3 »). The instantaneous `Track_GetPeakInfo` values were right.
- `check-silence.py` read **−150 dBFS** on the guitar track with a flat guitar battery: the track peak is post-FX and Jazz Box's gate (−62 dB) closes. A digital zero there does not prove the driver delivers zeros.
- Under the Golem Engine (earlier, latency session), engine xruns at 256 with DSP peaks ~80 % on Jazz Box: GPU enabled, see `docs/latency-windows-handoff-2026-11-29.md` §8b.
