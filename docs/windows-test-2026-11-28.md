# Windows test of the output stage — handoff note (2026-11-28)

> **Status: TO DO** — written on the Linux dev box for the agent session that opens on the Windows dev box (golem_3,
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

- Date and time (local):
- golem commit on this box (`git log -1 --oneline`):
- Golem Engine build used (dev tree and commit, or installed package version):
- Card and buffer:

| # | Result | What was seen |
|---|---|---|
| 1 | | |
| 2 | | |
| 3 | | |
| 4 | | |
| 5 | | |
| 6 | | |
| 7 | | |
| 8 | | |
| 9 | | |
| 10 | | |
| 11 | | |
| 12 | | |
| 13 | | |
