# Output mixer — trims per source

> **Status: PARTLY CODED** — one trim and mute per source, applied hot on the REAPER hardware send and followed by the recording mix, is built for cards with one output pair; per-destination levels for multi-output cards and console (class 3) integration are not.

Goal: balance what leaves the rack (instrument lanes, backing, sample, drums, looper, click) against
each other, whatever the card, without the user needing to know which card they have.

## 1. Two stages, two owners

| Level | Where in REAPER | Owner |
|---|---|---|
| Scene level | track `D_VOL` (`scene.level`, `golem_rig`) | the **preset** |
| Mixer trim | **`D_VOL` / `B_MUTE` of the track's output send** — its send to the output bus of its pair since 2026-11-28 ([output-stage.md](output-stage.md)), its hardware send without one | the **rig** (`config/mixer.json`) |
| Volume block (EXP pedal) | an FX on the guitar path, upstream | a playing control |

Rules that must not move:

- **Trims are rig state, not preset data.** A recall never touches them: your monitor mix does not
  change because the next song started.
- **0 dB is unity, and a little gain is allowed** (changed 2026-11-28 by the maintainer: "the click must be able to
  be really louder; the first time, everything is at the top"). Range −60…+10 dB (`mixer.DB_MIN`, `DB_MAX`); 0 dB =
  unity and the default, drawn as a line three quarters up the fader (double tap returns to it), −60 = send at zero.
  Above 0 dB the card can clip: it is the user's gesture. Looper loops keep their own level, capped at 0 dB (the
  JSFX). The Golem Engine needs the engine's `apply_out` clamp raised to +10 (golem-engine, next engine release).
- **The tuner mutes every source** (2026-11-28: "as on stage, nobody wants to hear the musician tune"). While it is
  armed, `mixer.applied_levels()` sends every source muted, without touching `config/mixer.json`; disarmed, the saved
  levels come back. The mute is always explicit (golem_rig leaves a source without `mute` untouched). A rebuild while
  tuning (REAPER rereads `config/mixer.json`) is followed by a fresh push. The tuner listens upstream of every send.
- **What happens after the sum** (a limiter and a room EQ per destination) is the contract of
  [output-stage.md](output-stage.md) (CODED on both engines; under REAPER the trim now sits on the source → bus send).
- **The Volume block stays a playing control**, upstream; the mixer acts downstream on the send.
  Never two authorities on the same stage.
- **Recording DIs stay raw**: they do not go through the mixer.

## 2. Model

`bridge/mixer.py` — **sources × destinations**, even with one destination, because the recording
mix is a second (virtual) one.

**Sources** (`summary()`, derived, never a hard-coded list):

- one per assigned input of the card's input map: id `in<ch>`, label = instrument, sub = `IN <ch>`
  (+ person) — [input-map.md](input-map.md);
- the keys lane when a controller is bound: `in<midi_input_base>`;
- service blocks `backing`, `sample`, `drums`, `looper` (`SERVICE_SOURCES`, from `preset.config.gen`)
  — **all listed always**, `present: false` when the current preset lacks them: strips are greyed,
  never removed, since levels survive song changes;
- with a Standard block, **one strip per part it plays** (`std-keys` Piano, `std-bass`, `std-drums`, `std-guitar` —
  `STANDARD_PARTS`, sub « standard »): the Standard has its own tracks (`Standard Keys`… created by
  `golem_chordseq.lua`), trimmed on their hardware send like any service track. `golem_rig` re-applies them at each
  build (`MIXER_SERVICE_TRACKS`) and `golem_chordseq` applies the saved trim when it creates a track on the first
  play (2026-10-20 — before, the Standard had no strip at all);
- with a looper present, **one strip per loop** (`loop:<i>`): its level lives in the preset's looper
  table and is applied in the JSFX at playback (`/api/looper` op `level`), not in `config/mixer.json`
  ([looper.md](looper.md));
- `click`, always.

**Destinations**: the output pairs declared in the input map, plus **Rec mix** (`virtual: true`),
which follows the main mix.

**Storage**: `config/mixer.json` = `{"levels": {<source>: {"db": -6.0, "mute": false}}}` (local
state). Absent = 0 dB, not muted.

## 3. API and engine path

| | |
|---|---|
| `GET /api/mixer` | `{sources, levels, destinations, db_min, db_max}` |
| `POST /api/mixer {source, db?, mute?}` | one strip (`mixer.set_level`) |
| `POST /api/mixer {levels: {src: {db?, mute?}, …}}` | a linked group — **one** write and **one** command for the whole gesture (`mixer.set_levels`) |

Every change persists, then `mixer.push()` writes the command `{"action": "mixer_apply", "levels":
<all levels>}` (idempotent), which `golem_watch.lua` routes to `golem_rig.lua` `handle_mixer()` —
**no rebuild**, no undo block (a fader drag emits several times a second).

In `golem_rig.lua`:

- `mixer_tracks_for(src)`: `in<n>` → every track named `Sandbox #Input <n>` or a sub-track
  (`…/<branch>` **or** `…#merge`) that is an *output* (a hardware send, or a send to the output bus) — on a split path it is the `#merge`
  track that carries the send. Services → fixed track names (`Backing Track`, `Sample`, `Drums`,
  `Looper`, `Click`). A missing track is not an error: the value applies at the next materialisation.
- `mixer_apply_track(tr, lv)` (`golem_outstage.apply_trim`): sets `D_VOL` / `B_MUTE` on the track's send to its
  output bus and on every hardware send left, **and**
  on its send to the `Recording` track (rec-follow). The PerfRec receive is post track fader, so
  without that copy the trim would never reach the take. The send destination is read natively
  (`P_DESTTRACK`), SWS `BR_GetMediaTrackSendInfo_Track` as fallback.
- After a rebuild, `route_monitor()` purges and recreates hardware sends; materialisation re-reads
  `config/mixer.json` (`read_mixer`) and re-applies the trims, then the output stage takes every stereo hardware send
  back through its bus (`golem_outstage.apply`).
- **Probe**: action `mixer_dump` writes `presets/.mixerdump.json` (`{sends: [{src, track, hw_db,
  hw_mute, rec, bus}]}`; `hw_*` is the track's output send, `bus` the output bus it goes through, or null) — the real state of the sends; a log says what was intended, the probe says
  what REAPER holds. Read-only; used by `tools/check-routing.py`.

## 4. Screen

`/live` ▸ mixer button → `app/live-mixer.js`: one strip per source, faders −∞…+10 dB with the 0 dB line, mute, absent
sources greyed.

**Grouping is not a mode**: each strip has a permanent link checkbox (it replaces the dB readout).
One checked = armed, its fader stays a normal fader. Two or more = coupled: moving one moves all by
the same delta, and a horizontal bar spans the gap between checked neighbours. The selection dies
when the mixer closes (an invisible persistent group is a trap).

**The delta is clamped, not the members**: clamping each member separately would crush the offsets
silently when one hits 0 dB. The common move is bounded so the group hits the wall as a block
(`−3 / −9` pushed up gives `0 / −6`). Since everything defaults to 0 dB, a fresh group can only go
down.

## 5. Card classes and doctrine

What decides the mixer is **the number of independent destinations the card delivers**.

| Class | Examples | Destinations | Who mixes |
|---|---|---|---|
| 0 — one pair | Volt 276, AudioBox iTwo, Scarlett 2i2 | 1 | golem, necessarily |
| 1 — two pairs | Scarlett 4i4, Volt 476 | 2 (room + one headphone mix) | golem |
| 2 — 4 to 8 outputs | 8×8 interfaces | 3–4 pairs | golem |
| 3 — digital console | XR18, X32 | aux buses + main | **the console** |

A headphone jack is usually **not** a destination: on entry-level cards it mirrors outputs 1–2. ALSA
gives the **number** of channels, never their **independence** — that must be declared in the card
descriptor ([gear-registry.md](gear-registry.md)), never guessed.

**Doctrine: golem only mixes what the hardware cannot.** Classes 0–2: golem mixes, one hardware send
per destination with its own volume. Class 3: the console mixes better and already has its app.

## 6. Not built

- **Per (source, destination) levels.** Today each source has one trim applied to all its hardware
  sends; the mute is per source. A multi-output card needs N sends per source (one per destination)
  with their own `D_VOL`, so that e.g. the click goes to every in-ear and never to the room.
- **Declaring output independence** in the card descriptor.
- **A decoupled recording mix** (today it follows the main mix).
- **Class 3**: send sources discretely and step aside, or drive the console over OSC — undecided.
- Per-source metering (`state.levels` covers guitar and voice only).
- Whether a preset or mode may *propose* a mix without imposing it.

## 7. The rehearsal rack on the XR18 — who goes through golem (PROPOSED)

> **Status: PROPOSED** (2026-11-28, with the maintainer). Nothing measured on the XR18 yet: every figure below is a
> prediction to check the day the rack and the console are together ([low-latency-linux.md](low-latency-linux.md) §4).

The rule: **a source goes through golem only when golem brings something the console cannot** (amps, scenes at the
foot, kits, synths). Everything else is monitored by the console's own mix, which adds about 1 ms (a retailer figure,
unverified) instead of golem's round trip (~10 ms predicted at 128 × 2 with seven instruments).

| Source | Path | What the player hears (predicted) |
|---|---|---|
| Voices | mic → XR18 channel → aux mixes, the console's EQ/comp/FX; or the singer's own pedal | ~1 ms |
| Drums (a module with audio outs) | module L/R → XR18 → aux mixes; the module's USB-MIDI → golem, for takes | the module's own delay + ~1 ms |
| Guitars, bass | XR18 input → golem (NAM, scenes) → XR18 USB return | ~10 ms at 128 × 2 |
| Keys, pads | USB-MIDI → golem's instruments | ~7–9 ms (output side + MIDI) |

- **One voice per destination.** The same voice in a monitor twice — direct from the console and processed by golem
  ~10 ms later — sums into a comb filter. If golem processes a voice (pitch correction, harmonies), it feeds only the
  front of house or the recording, never the singer's monitor.
- **Drums**: the drummer is the most latency-sensitive player, hence the module's own sound for monitoring. This is the
  "both" mode of [drums-kit.md](drums-kit.md) (audio pair + MIDI) — but the module's audio is **not** a golem lane,
  which would delay it like a guitar. Lost: golem's kits per song and scene, unless the module accepts program changes
  from golem (module-dependent, not checked). A module whose own sounds are worse than golem's kits (the Alesis Nitro)
  may still go through golem: decided by ear.
- **Voice effects per scene** would need golem to drive the XR18 (its snapshots or FX over OSC) — the class-3 question
  of §6, still open. Until then the console's settings stay put, or the singer uses a pedal.
- **Not done by golem**: the console's direct monitor routing is set by hand in X-Air Edit.

**What golem already does for this** (read in the code, never run on an XR18):

- The XR18 is recognised as a console (`outstage.is_console`, by its name): golem's room EQ, comp and AUX are off, only
  the limiter guard stays ([output-stage.md](output-stage.md) §10).
- Each lane picks its output (`out_sel`, [preset-format.md](preset-format.md)): guitars, bass and keys can each come
  back on their own USB return and the console makes the monitor mixes.
- Seven lanes in a patch, keys and pads over USB-MIDI: ordinary lanes.
- The click can change output (`golem_click.lua route_out`): on its own return, the console sends it to the drummer.
- Voices: nothing on golem's side — the rehearsal patches simply have no voice lane.

**Recording everything, the direct sources too.** A take only holds the inputs that have a lane (`store.py`, the take
sources come from the lanes): a mic monitored by the console alone is not in it. The way, already there: give it a
lane — a voice lane on the mic's input, the drum module's pair as an audio lane — and **mute that lane in golem's
mixer**. It reaches no monitor (the singer still hears only the console), and the take keeps its raw track
(`DI-Sandbox-Input-N.wav`): a muted strip's DI stays recorded, proven on the Golem Engine's recording bench
([ardour-plan.md](ardour-plan.md), lot 3). `Mix.wav` follows the mixer, so it leaves the muted lanes out: the full mix
is made afterwards from the separate tracks, all on the card's clock. To check in X-Air Edit: where the XR18 taps what
it sends over USB (before or after its EQ and effects).

**What is not known yet or not built:**

- **The XR18 has never been plugged into golem** (`config/cards/XR18.json`: declared, never probed): its 18 inputs, the
  input picker per lane, Hi-Z on channels 1–2 only.
- **Drums as "MIDI for takes, sound from the console"**: under REAPER a MIDI lane is captured muted or not
  ([drums-kit.md](drums-kit.md) §7); under the Golem Engine MIDI takes are proven for a keys lane, not for a drums lane.
  A drums lane **without sound**, only to capture, is not checked: muting it may be enough, or it needs a small
  "capture only" mode.
- **Voice effects per scene**: the console driven over OSC (§6) — optional, not built.
- **Per-destination levels on golem's side** (§6): not needed here, the console does it.

**To check at the build:** `tools/check-roundtrip.py --card XR18` (the console's own share, predicted 4–6 ms); a
seven-instrument patch played two minutes at 96 × 2 then 128 × 2, xruns and the busiest core on CPU Cores; the drum
module's own delay; whether the singers accept the console's ~1 ms path.
