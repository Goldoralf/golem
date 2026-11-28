# Output stage — a rack per destination: room EQ, comp, limiter, reverb and delay

> **Status: CODED** (2026-11-28) — under REAPER and under the Golem Engine (engine side in `golem-engine`, next engine
> release), **not measured on the rig** (§13 is still to do). Fixed the same day: asked by the maintainer ("would a compressor or an EQ in the mixer
> be worth it, on the master of REAPER or Ardour?"), reviewed by the sound-engineer agent; screen chosen by the
> maintainer from three mockups (**B**, the rack below the strips: `~/golem-history/mockups/mixer-rack-below.html`,
> outside the public repository like every mockup). Last two points settled by the maintainer: the AUX returns **are**
> in the recording (§6, §9); your own presets are **not** synced with golem.fm for now (§7, a later contract). It extends
> [mixer.md](mixer.md): the trims stay what they are; this adds what happens **after** the sum, before the card, and two
> shared effects fed by sends. What the code does, and where it differs from the text below: §15.

## 1. Why

Since 2026-11-28 a mixer trim goes up to +10 dB (the click had to be able to be really louder). That reopened a gap
that already existed in both engines:

- **The current safety limiter cannot see what the trim adds.** `golem_safety.jsfx` (ceiling −1 dBFS, no lookahead)
  is the last FX of every lane track (`reaper/Scripts/golem_rig.lua`, `ensure_safety_limiter`). REAPER FX run before
  the fader, so the order is: ceiling −1 dB → scene level (`D_VOL`) → mixer trim (hardware send `D_VOL`). A +10 dB
  trim, or a positive scene level, goes past it; the code comment already says so. The Golem Engine has the same
  order: gfx-limiter last on the lane, then `apply_out` puts the trim on the route gain.
- **No sum is limited.** Each lane is capped on its own, so two lanes can still sum to about +5 dBFS. Click, backing,
  drums and the Standard parts have no limiter at all.
- **Nothing adapts the sound to the room** (speakers, a small or boomy room, headphones) without editing every preset,
  and nothing gives the monitor mix some space (a reverb, a slap on the voice) without touching the songs.

## 2. What it is — and what it is not

**One rack per destination** (a card output pair, later a headphone send), not on "the master": today there is no
common bus (every source has its own hardware send under REAPER, every route outputs straight to the card under
Ardour), and the mixer model is already sources × destinations ([mixer.md](mixer.md) §2).

Five units, always present, each switched on or off — never shown as pedals, even though golem-fx plays them:

| Unit | Where | Default |
|---|---|---|
| **Room EQ** | insert on the destination bus | off |
| **Comp** | insert on the destination bus | **off** (the maintainer wants it available; see §5) |
| **Limiter** | insert on the destination bus, last | **always on**, cannot be switched off |
| **Reverb** | AUX: a return fed by a send from each strip | off |
| **Delay** | AUX: a return fed by a send from each strip | off |

Order on the bus, fixed: **trims → float sum (sources + AUX returns) → mono fallback (if on) → room EQ → comp →
limiter → card.** The mono sum comes before the limiter because L+R adds level; the AUX returns enter the sum, so the
limiter catches them too.

**Not in it:**

- **No EQ or compressor per strip.** Lane chains carry their own comp and EQ blocks: the mixer doses, the preset
  sculpts. Two authorities on one stage is what [mixer.md](mixer.md) §1 forbids.
- **Not the effects of a song.** A voice that wants a big reverb on a ballad keeps it in its chain, per song. The AUX
  is the space of the monitor mix, the same for every song.
- **The per-lane `golem_safety` stays.** It also does the rebuild fade (gmem `golem_out`) and the NaN guard; moving the
  fade to the bus would cut the click and backing at every recall, and services never fade.
- **Not now**: maximizer or exciter (loudness, not protection), multiband compression, talkback (needs its own mic), a
  ducker on the backing, a separate headphone mix (it will be a second destination with its own rack).

## 3. The limiter — always on

| Setting | Value | Why |
|---|---|---|
| Plugin | **gfx-limiter** (golem-fx, same plugin on both engines) | `golem_safety.jsfx` as the REAPER fallback if golem-fx is absent. Not the `limiter` block of `effects.json` (x42 DPL, mono) |
| Lookahead | **0** | at 256 samples the round trip is ~10.7 ms; ReaLimit's 10 ms lookahead was already heard ("j'ai des lag", 2026-10-14) |
| Ceiling (Threshold) | **−1 dBFS**, sample peak (True Peak off) | the 1 dB margin absorbs most inter-sample overs; true-peak oversampling would add latency |
| Stereo Link | 100 | the image does not move |
| Release | **~80 ms fixed, or Auto Release** | the lane value (15 ms) modulates a full mix with bass and kick; measured with a 41 Hz tone into the ceiling before fixing it |
| Style / Clip Softness / Input Gain | clean (0) / 0 / 0 | a guard, not a sound |
| Latency the plugin reports | **must be 0**, on both engines | checked when coded |

**Seen, not hidden.** A limiter makes +10 dB safe for the converter but hides gain-staging mistakes, so:

- the rack shows the **gain reduction** (LEDs at the left of the rack bar, the value on the unit's display);
- when the reduction exceeds **1 dB more than 5 % of the time over 10 s**, or a peak above **3 dB**, the mixer header
  says **"Limiter working often — lower the trims"** (never a modal);
- this needs a **gain-reduction telemetry path** (an output parameter or gmem from gfx-limiter, read like the meters).
  The catalogue shows none today: it is part of the work.

## 4. The room EQ — three controls

Minimum-phase IIR only, latency 0, on **gfx-eq** with everything dynamic off (`Auto Gain` 0, `De-harsh Range` 0):

| Control | Range | gfx-eq parameters |
|---|---|---|
| Low cut | Off / 60 / 80 / 120 Hz | `Low Cut`, `Low Cut Slope` |
| Tilt | −6 … +6 | `Tilt` |
| Boom | 0 … −9 dB (cut only) | `Lows`, `Low Freq` fixed around 150 Hz |

A touch screen, a musician: three things to understand, not an equaliser.

## 5. The comp — available, off

The sound-engineer review advised against a glue compressor on a live band (it pumps the click and the backing
against the players, and lane presets already compress). The maintainer keeps it **available and off by default**,
for a duo on backing or an acoustic set; its sheet says so in one line. On **gfx-comp**, three controls mapped onto
its parameters: **Amount** (`Threshold` with a gentle `Ratio`, 0–6 dB of reduction), **Speed** (Slow / Medium / Fast:
`Attack` and `Release` pairs, or `Auto Release`), **Makeup** (`Makeup`, auto by default); `Stereo Link` 100. Reported
latency 0.

## 6. Reverb and delay — shared effects fed by sends

One reverb and one delay **per destination**, on AUX returns:

- **Sends.** Each strip has a send level per AUX (−∞…0 dB), set with the faders in **"Reverb sends"** / **"Delay
  sends"** mode (the header segment; the faders turn purple and show the sends, like "sends on fader" on a console).
  Stored per source in `config/mixer.json` next to the trim (`sends: {reverb, delay}`), pre-trim or post-trim:
  **post-trim** (a strip pulled down sends less — what a musician expects).
- **The click stays dry, always** (no send). **The backing is dry by default** (it carries its own space); its send
  can be raised.
- **Wet only.** The returns run gfx-reverb and gfx-delay with **Kill Dry** on: the dry sound never goes through them,
  so it gets **no latency** from them.
- **Return level** on each unit (−∞…+6 dB); the return enters the bus before the room EQ and the limiter.
- **Reverb** (gfx-reverb): **Character** (the preset: Ambience, Room, Studio, Hall, Plate, Spring → `Algorithm`, `Era`,
  `Early Reflections`), **Decay**, **Pre-delay**, **Tone** (`High Cut`/`Low Cut` pair), **Return**. Low cut fixed
  around 200 Hz on the return so the reverb never muddies the bass.
- **Delay** (gfx-delay): **Time** (Slap, Doubler: fixed ms; Quarter, Dotted eighth, Ping-pong: **follow the song's
  tempo**, which golem knows), **Repeats** (`Feedback`), **Tone** (`High Cut`), **Return**. `Ducking` on by default on
  the voice-led presets: the repeats dip while someone sings.
- **The recording**: the Rec mix is the mix that is heard, so the **AUX returns are sent to the Recording track** too
  (the room EQ, the comp and the bus limiter are not: see §8).

## 7. Presets — factory ones, and your own

Every unit has **factory presets** and **your own**, next to its individual controls (the sheet opens from the unit
in the rack bar):

| Unit | Factory presets | Your own |
|---|---|---|
| Room EQ | Flat · Small room · Boomy room · Headphones · Bright speakers · Dark speakers | yes |
| Comp | Gentle glue · Duo on backing · Acoustic set | yes |
| Limiter | Standard −1 dB · Cautious −3 dB · Quiet room −6 dB | **no** (a safety, not a sound) |
| Reverb | Ambience · Room · Studio · Hall · Plate · Spring | yes |
| Delay | Slap · Doubler · Quarter · Dotted eighth · Ping-pong · Tape echo | yes |

- **A preset is the values of the unit's controls** — not its on/off, not the sends, not the return of another unit.
  Picking one sets the controls; touching any control afterwards shows **"● modified"** next to the unit's name.
- **"＋ Save as…"** names the current values as one of your own presets. Your presets are renamed or deleted from
  their chip (long press); factory presets are read-only and always there.
- **Where they live.** Factory presets: one file in the repository (`library/output-presets.json`, factory content,
  versioned with the code). Your own: `config/output-presets.json` — **local state**, in `.gitignore` like
  `config/mixer.json` (rule 2 of CLAUDE.md; `bridge/local_state.py` only lists files that *used to be* tracked, which
  neither ever was). **Not synced with golem.fm** (the maintainer, 2026-11-28: later, in a contract of its own).
- Delay times in presets are **note values** (1/4, dotted 1/8) or milliseconds (Slap, Doubler), never a tempo: the
  song gives the tempo.
- Factory values are fixed by ear on the rig before shipping (the names say the intent; the numbers are not in this
  contract).

## 8. Global, per song or per place

**Never per song.** A song change never touches what the musicians hear back ([mixer.md](mixer.md) §1); a room EQ
or a reverb that changed with the preset would break that rule, and the room does not change between two songs.

- **Stored per destination of a card**, in `config/mixer.json` (rig state, never in a preset, never in the
  repository): keyed by the card's `usb` id and the output pair. Plug the Volt at home and the XR18 at rehearsal:
  each keeps its own rack.
- **The limiter** is the same everywhere (only its ceiling is a setting).
- **Modes** may later point to a named room profile in their local overlay, the way they declare a `card`
  ([modes.md](modes.md)). Factory modes ship none: a room is a local fact.

## 9. The recording

The Rec mix is fed by the source tracks after their fader, not by the bus: **no room EQ, no comp on it** (record the
mix, not the room correction), the AUX returns **yes** (§6), DIs stay raw. Takes are written as **24-bit integer PCM**
(`bridge/disk.py`: `pcm_s24le`): a sum above 0 dBFS clips inside the file. So the **Recording track gets its own
limiter** (gfx-limiter, same settings, Lookahead 0). Moving takes to 32-bit float was considered and set aside: a
third more disk per lane, and files that some tools read badly.

## 10. Consoles (card class 3, the XR18)

When the card is a console, the console's EQ and effects are better: the **room EQ, the comp and the AUX are off and
hidden**. The **limiter stays**, as a −1 dBFS guard on each output after its trim, because overs clip the USB stream
too. When sources go out discretely (one console channel each), there is no sum bus: each discrete output gets its
guard. Aim around −18 to −12 dBFS average with trims near 0 and let the console do the rest.

## 11. The screen (mockup B)

In the `/live` mixer, the rack **replaces the text panel below the strips**; the strips keep the full width.

- **The rack bar**: "OUT 1-2 RACK" with the limiter's gain-reduction LEDs, then the five units in a row (Room EQ,
  Comp, Limit │ Reverb, Delay — inserts, then the AUX in purple), each a 1U unit with its power LED, its name and a
  small display (the preset and one value), and at the end **Dim −20 · Mono · Mute all**.
- **A tap on a unit opens its sheet** in a drawer over the lower half of the strips, in the unit's colour: name,
  "● modified", On/Off (the limiter: "🔒 Always on"); a row of **Factory** presets, a row of **Mine** with "＋ Save
  as…"; the controls; the EQ curve for the room EQ; for an AUX, a button **"Reverb sends on the faders ›"**; a one-line
  note; Close.
- **The header** gets the segment **Mix · Reverb sends · Delay sends**; the limiter warning sits in the header too.
- **Dim** (−20 dB, one tap), **Mute all** (the tuner's mute, already coded, reused), **Mono** (momentary, never
  stored).
- 1024×600 without scrolling; the phone Companion gets the rack later (not in this contract).

## 12. Engines

- **REAPER**: one bus track per destination, **armed** (`I_RECMODE = 2`: an unarmed service track leaves the live
  graph, [pitfalls/reaper.md](pitfalls/reaper.md)). Each source's hardware send becomes a send to the bus; **the trim
  stays on that send's `D_VOL`** (the mixer does not change meaning). Two AUX return tracks per destination (reverb,
  delay), armed, each fed by a send from every source (`D_VOL` = the send level, post-fader) and sending to the bus.
  The bus carries the hardware send. `mixer_dump` and `check-routing` confirm the routing.
- **Golem Engine**: one bus route and two AUX routes per destination, the source routes connected to them; route gain
  stays the trim, aux sends are Ardour sends. The engine's `apply_out` clamp follows `mixer.DB_MAX` (+10 dB, raised on
  2026-11-28 in golem-engine, next engine release).
- Same golem-fx plugins on both: the sound is the same whichever engine plays.

## 13. Before it ships — measured, not assumed

- Loopback round-trip latency before and after the bus (budget: no added latency on the dry path). **Watch the delay
  compensation at the bus**: every source now sums in one track, and REAPER aligns a summing point to its slowest input
  — a lane with a plugin reporting latency could delay the click and the backing with it. Measure the click path with
  and without such a lane.
- The latency each plugin reports, on both engines (must be 0 for EQ, comp, limiter; the AUX returns are wet only).
- CPU: one reverb and one delay per destination, measured with `tools/check-cpu*` on the rack.
- `tools/check-scene-gap.py` and `tools/check-scene-latency.py`: scenes do not touch the bus, measured anyway.
- `pytest tests/test_rig_lua.py` for the REAPER routing; tests that the bus and the returns are armed, that the trim
  lands on the source → bus send, that the click never gets a send.
- Played on the rig: a +10 dB click, two loud lanes, a recall, a reverb on the voice, a tempo-synced delay across a
  tempo change — the limiter catches, the warning shows, nothing fades that should not.

## 14. Decisions this contract fixes

1. A bus per destination; the trim stays on the source → bus send; the bus is armed.
2. The per-lane `golem_safety` stays (fade, NaN guard).
3. gfx-limiter: Lookahead 0, ceiling −1 dBFS sample peak, Stereo Link 100, release ~80 ms or auto, reported latency 0;
   always on.
4. A gain-reduction telemetry path and the warning thresholds of §3.
5. Room EQ: three controls on gfx-eq, IIR, latency 0, Auto Gain off.
6. Comp: available, off by default, three controls, latency 0.
7. Reverb and delay on AUX returns, wet only, post-trim sends; the click never sent, the backing dry by default;
   delay times follow the song's tempo.
8. Presets: factory ones per unit (none of your own for the limiter) in `library/output-presets.json`; yours in
   `config/output-presets.json`, local and ignored by git; "● modified" after a touch.
9. Stored per card (`usb`) and output pair in `config/mixer.json`; never per song, never in a preset; a mode may
   reference a room profile later.
10. The mono fallback moves to the bus, before the limiter.
11. Rec mix: AUX returns yes, room EQ and comp no; its own limiter (takes are 24-bit integer).
12. Class 3: no room EQ, no comp, no AUX; a guard on each discrete output.
13. The screen of mockup B: the rack bar under the strips, a sheet per unit, the sends segment in the header; Dim,
    Mute all, and a momentary Mono never stored.

## 15. As coded (2026-11-28)

| What | Where |
|---|---|
| Rack state, presets, sends, Dim / Mono / Mute all, the engine payload, the limiter telemetry and its warning | `bridge/outstage.py` |
| Factory presets | `library/output-presets.json` (values are starting points, not yet fixed by ear) |
| Sends stored next to the trim; `mixer_apply` carries the stage; `presets/.output-stage.json` written at bridge start, before every rebuild and on every change | `bridge/mixer.py` (`push`, `write_stage`), `bridge/recall.py`, `bridge/app.py` |
| API | `POST /api/mixer/rack` `{key, unit, on?, preset?, values?}`, `POST /api/mixer/send`, `POST/PUT/DELETE /api/mixer/presets`, `POST /api/mixer/live`, `GET /api/mixer/meter`; `GET /api/mixer` gains `rack` and `sends` (`bridge/routes_system.py`) |
| REAPER: bus, inserts, AUX returns, rewiring, trims, Recording limiter, the tick | `reaper/Scripts/golem_outstage.lua`, called by `golem_rig.lua` (end of every build, every `mixer_apply`) and `golem_watch.lua` (every second: a service track that recreated a hardware send is taken back through the bus) |
| Mono and gain-reduction metering | `reaper/Effects/golem_bus.jsfx`, two instances on the bus (first and last FX); `golem_watch` publishes `presets/.bus.json` ~4×/s |
| What is a source, for the recording and the demos | `golem_perfrec.lua`, `golem_preview.lua`: an *output* is a hardware send **or** a send to an output bus (`golem_outstage.is_output`); the bus itself is not recorded |
| Screen | `app/live-rack.js` (rack bar, unit sheets), `app/live-mixer.js` (the Mix / Reverb sends / Delay sends segment, purple send faders, the limiter warning) |
| Golem Engine | see "Under the Golem Engine" below |
| Tests | `tests/test_outstage.py` (bridge), `tests/test_outstage_lua.py` (the engine under lupa on the fake REAPER) |

Where the code differs from the text above, on purpose:

- **Track names**: `golem Out 1-2` (the bus), `golem Reverb 1-2`, `golem Delay 1-2`. Without `.output-stage.json` (a
  bridge from before) nothing changes: sources go straight to the card as before.
- **Only a rebuild builds the stage.** Creating the stage tracks, loading the golem-fx plugins and removing what is no
  longer wanted happen in `materialize`, during the rebuild's own freeze and **before** the live map is written (it
  stores track numbers the EXP pedal and the knobs aim at). A fader gesture, a rack change and the watch tick only set
  values (a parameter signature per FX skips unchanged ones) and never delete a track: an AUX that is no longer offered
  is muted until the next rebuild. So the stage appears at the first recall after the bridge writes its file.
- **Without gfx-limiter** the bus and the `Recording` track fall back to `golem_safety.jsfx` with its new `Rebuild fade`
  slider set to *Never fades* (and 80 ms release): the lane fade would otherwise cut the click, the backing and the take
  at every recall. The log says it loudly.
- **The click changing output** (`golem_click.lua route_out`) drops its sends to the stage tracks too, so it is never
  heard twice or kept on its old pair.
- **Gain-reduction telemetry** (§3) is not an output of gfx-limiter: `golem_bus.jsfx` measures the block peak right
  before the limiter (after the room EQ and the comp, so a low cut never reads as limiting) and after it; their ratio
  is the reduction. Bus FX order: room EQ → comp → `golem_bus` pre (Mono) → limiter → `golem_bus` post. Thresholds of the warning as in §3, decided in the
  bridge (`outstage.WARN_BUSY`, `WARN_PEAK`).
- **The mono fallback is not moved yet** (decision 10): it stays per lane as before. The bus has its own **momentary**
  Mono (`golem_bus.jsfx`, before the inserts).
- **Mono outputs** (`out_sel` "1" or "2") are not taken through a bus in this version: they keep their hardware send.
- **Dim** is the bus track volume (after the limiter, so the recording never hears it); on a console (class 3, no bus
  inserts but still a bus with its guard) the bridge also lowers every trim by 20 dB.
- **Class 3** is recognised by `console: true` in the card's registry file, or by its name (XR12/16/18, X32, X Air,
  M32, MR12/18, Wing). It keeps the bus with the limiter only; the room EQ, the comp and the AUX are not offered.
- **The delay follows the song's tempo** through the host tempo (gfx-delay's synced `Time` values); Slap and Doubler use
  its free time (95 ms, 28 ms).
- **Your own presets**: long press on one to rename or delete it.
- **Recording**: the limiter sits on the `Recording` mix track only; the per-source `Recording:*` tracks of the multitrack
  mode have none.

### Under the Golem Engine (2026-11-28)

| What | Where |
|---|---|
| Bus, inserts, AUX returns, sends, the limiter measurement, the probe | `golem-engine/golem/engine/golem_outstage.lua`, loaded by `golem_watch.lua` |
| Mono and peak metering | `golem-engine/golem/engine/scripts/golem_bus.lua` (DSP Lua, vectorised `ARDOUR.DSP` calls only) |
| What the bridge sends | `plan.outstage` with every `rig_recall` (`bridge/engine/ardour.py`), `outstage` with every `mixer_apply`; each unit carries its golem-fx VST3 class id (`vst3`) |
| Bench | `tools/check-engine-ardour.py --only outstage` (the real engine, dummy card): bus and plugin order, the lane and every service through the bus, AUX returns, post-fader sends, the click never sent, the measurement, Dim, a second recall, a pair removed |

How it differs from REAPER:

- **Routes**: `golem:out:1-2`, `golem:aux:reverb:1-2`, `golem:aux:delay:1-2` (Ardour writes `golem-out-1-2` in port
  names). Built when the engine starts (from `presets/.output-stage.json`) and at every recall, before the rig's routes;
  a fader gesture only sets values.
- **No rewiring of sources**: `golem_watch.physical (false)` returns the bus input in place of a covered card port, so
  every route that connects "to the card" — lanes, click, drums, standard, backing, samples, looper — lands in the bus.
  A **mono** output (`out_sel` "1") goes through the bus too here.
- **Sends** are Ardour internal aux sends placed just before the route's main outs (after its fader, so after the trim);
  the route's mute mutes them.
- **The measurement** is per 250 ms window, not per block: each `golem Bus` keeps its peak since the last read, the
  watch reads both and resets them; `presets/.bus.json` also carries `pre_db` and `post_db`.
- **Recording**: the mix take taps the source routes (unchanged) plus the AUX returns. An Ardour track records its
  **input**, before its plugins, so the take's limiter cannot sit on the recording track: it is a bus of its own,
  `golem:limit:rec` (gfx-limiter, no lookahead, −1 dBFS), between the sources and the mix track (`golem_watch.rec_link`).
  Without a stage file there is no such bus and the take is wired as before. The bench records a take through it: with
  its ceiling pulled to −24 dBFS the file peaks at −24.0; at −1 dBFS the take keeps the lane's level.
- **+10 dB under this engine**: an Ardour fader stops at its `max-gain` (+6 dB by default) — a +10 trim stayed at +6.02.
  `golem_watch` raises `max-gain` to +10 dB before opening the session (a fader takes its bound when its route is made).
- **Without gfx-limiter**: `golem Safety` (Lua, no fade under this engine), release 80 ms.
