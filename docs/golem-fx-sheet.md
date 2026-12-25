# The golem FX block sheet

> **Status: CODED** (2026-11-13; one-screen drawer 2026-11-15), on golem-fx's full descriptors (`visuals/data/descriptors.json`, golem-fx 405c90d:
> 24 pedals, 405 settings, 83 groups). Asked by the maintainer: "a new sheet with each pedal's settings, as golem-fx
> planned them".

Related: [golem-fx-reaper.md](golem-fx-reaper.md), [designer-glyphs-pedals.md](designer-glyphs-pedals.md).

## 1. What the maintainer sees

A block that golem-fx plays **here** (Golem Engine, or REAPER with the plugin installed) opens a sheet built from its
pedal's descriptor, in the drawers' usual cells (dials, selects, switches, EXP chips, scene overrides):

One screen, no Presets or Expert tab since 2026-11-15 (mockup "Chorus drawer", approved by the maintainer):

| Part | Content |
|---|---|
| **Preset column** (left, full drawer height) | the block presets for the lane's instrument (or All), searchable; a tap loads one and the knobs move under your eyes (`app/designer-block-presets.js`) |
| **Front panel** (right) | exactly the controls the pedal face draws, in its order, under golem-fx's names |
| **More ▸** (under the face) | the expert groups, one at a time. A group with a **Custom** switch follows the profile (dimmed) until you touch one of its settings: that turns its Custom on by itself (orange dot); **↺ Back to profile** turns it off. The switch itself is no longer shown |
| **Footer** | the preset in play, `modified •` as soon as a knob leaves it, **↺ Revert**, **Save as…** |
| **MIDI assign** (tab) | unchanged |

The preset in play is the one whose every setting is the block's current value (`matchPreset`), else the last one
loaded in this drawer (then shown modified). Every block with block presets gets the preset column, golem-fx or not.

Where golem-fx does not play the block, the sheet is the catalogue's, as before. The pedal drawn in the Designer's
pedal view shows the block's real settings (scene first).

## 2. Where the settings come from

The **descriptor** of each golem-fx plugin is in `library/catalog/golem-fx-plugins.json` (written by
`tools/sync-golem-fx-manifest.py`): golem-fx's `visuals/data/descriptors.json` when it exists, otherwise a provisional
one taken from the pedal faces (front panel only: names, ranges, defaults, option labels; no units, no groups).

`bridge/golem_fx.py` merges it with the catalogue, per type:

- a descriptor setting that **is** a catalogue knob (same plugin name, through the engine table) keeps the catalogue's
  id, range and mapping: presets keep their values, and REAPER without golem-fx still plays it; it takes golem-fx's
  name as its label;
- the others become new knobs: golem-fx's id (`gfx_` + id if it collides with a catalogue id of another meaning), the
  plugin's units and range, raw values, `engine_only: "golem"`; the compiler removes them wherever golem-fx does not
  play the block;
- catalogue knobs the plugin does not have stay, hidden;
- a catalogue list that is the **start** of the plugin's (same order) keeps its labels and gains the plugin's extra
  choices: the Delay's Time gains 1/2, 1/4T, 1/16• and Free; Wah Color gains its four extra models;
- a `depends` value is translated into the block's vocabulary (a plugin label becomes the catalogue's label of the same rank);
- golem-fx's reference presets (12 for the Chorus) are factory block presets, only where golem-fx plays the block.

Readers: `/api/effects` (`params` + `gfx_sheet` for those types), the compiler (ranges, removal), the Golem Engine plan,
and `golem_rig.lua` (`apply_golem_fx`, the same key rule, values normalized on the plugin's ranges).

## 3. The descriptor asked of golem-fx

Per crate: `name`, `class_id`, `blocks`, `front` (ordered ids = the face), `groups` (`id`, `name`, `custom` bool id or
null, `params`), `params` (`name`, `kind` float/enum/bool, `min`, `max`, `default`, `unit`, `display` lin/log,
`decimals`, `options`, `exp`, `structural`, `depends` {param, equals}, `help`), `presets`. Every parameter is in
`front` or exactly one group; ids follow golem-fx's contract (added, never renamed or removed).

## 4. Blocks only golem-fx plays

`met` (Met Gate, dynamics), `emet` (Emet Overdrive, drive) and `shem` (Shem Boost, drive) — catalogue v43, golem-fx
be2380b, status `testing` — have no original plugin. Their catalogue entry carries a `quarantine` that starts with
"golem-fx only": `rig.quarantined_types()` lifts it wherever golem-fx plays the type, so they are offered, compiled and
in the AI's vocabulary there and nowhere else (Windows, macOS, REAPER without the plugin). `/api/effects` lifts a
quarantine on every OS (before 2026-11-13 only on Windows/macOS: on Linux the drawer still hid a type golem-fx plays).
Their catalogue params are the front panel under golem-fx's ids; the expert groups come from the descriptor.
golem-fx's visuals list the blocks of their catalogue snapshot: `app/golem-visuals.js` attaches a type the rack's
catalogue gained since to its face (`face.blocks`).

`golem-double` (Golem Double, pitch, **voice lanes only** — catalogue v44, golem-fx 87c55ea) is the same kind: a live
vocal doubler (a double an octave below, formants kept or moved; the dry voice has no latency). The rack calls it `golem-double`,
not `golem`: the product's name is not a block type (`golem:golem` in the FX names, the drawer search, the AI's
vocabulary); golem-fx aligned its face, glyph and snapshot (56616d1). `/api/effects` also gives every golem-fx type its
crate (`gfx_crates`), so the app draws the right pedal even for a type golem-fx's snapshot does not list yet. Put a de-esser and a gate before it.

`glitch` (Glitch, modulation — catalogue v45, golem-fx aa7851f, the maintainer's go on 2026-11-14) is the same kind: a
spectral glitch (the sound cut into spectral bins, then held, scattered or reshaped: 30 effects; Sustain makes a pad of
what you play). Its front panel is Effect, Amount, Sustain, Mix. It is **stereo by nature** (2/2 first, it also plays
1/1): put it on a stereo lane. The dry is never delayed; the wet trails by the analysis window (size + size/4: 2,560
samples, 53 ms at 48 kHz, at the default size). The plugin reports no latency unless its expert `align` is on, which
delays the dry to match: a **setup** setting, never a scene value. There is **no footswitch action** (no `foot_mode`,
no trigger: you set it before playing), and 17 factory presets (golem-fx e2fbdd9, default "Ringing partials"; none turns `align` on), values tuned after the maintainer listens.

**Catalogue v47** (golem-fx 9c573f0, the maintainer's go on 2026-11-15) adds fourteen blocks of the same kind, golem-fx
only, status `testing`; the engine-stall bench passed under REAPER on 2026-11-15 (12 switch-ons each, 4 ms at worst); their params are the descriptor's front panel and their factory presets are
seeded (223 files):

| Type | Name | Category | Roles | What golem must know |
|---|---|---|---|---|
| `swell` | Auto Swell | dynamics | guitar, bass, keys | keyed (`key: true`, the lane's DI); expert `lookahead` reports 3–25 ms: setup only |
| `transient` | Transient Shaper | dynamics | guitar, bass, voice, drums | keyed; Attack / Sustain are gains in dB; `lookahead` 1–5 ms, setup only |
| `mb-comp` | Multiband Comp | dynamics | guitar, bass, voice, keys | `phase` Linear reports 42.7 ms at 48 kHz: setup only |
| `ducker` | Ducker | dynamics | every role, drums included | keyed on the lane's own DI; another lane or a service bus as key is **not routed** yet; Pump needs no key |
| `widener` | Stereo Widener | utility | guitar, bass | 2/2 only (turns a lane stereo); voice and keys lanes do not offer `utility` |
| `bass-di` | Bass DI | preamp | bass, guitar | `low_note` should follow the lane's tuning (not written yet: 41.2 Hz default) |
| `tape` | Tape | lofi | guitar, bass, keys, voice, drums | the wet and the dry carry the transport's delay (0.8 ms at the defaults, up to 40 ms) |
| `dist` | Dist | drive | guitar, bass | ~20 % of a core in mono |
| `fuzz` | Fuzz | drive | guitar, bass | ~21–23 % of a core; `pickup` should follow the lane's instrument (not written yet) |
| `radio` | Radio | lofi | voice, guitar, keys, drums | |
| `vocoder` | Vocoder | modulation | voice, guitar, keys | carrier from the lane itself (Tracked, Drone, Noise, Self); Key Input and Talk Box come later |
| `acoustic-sim` | Acoustic Sim | amp | guitar | a full rig: a `cab` after it is flagged by `rig.stacked_cab`; its body data's attributions are in Settings ▸ About (`provision/components.json`) |
| `sustainer` | Sustainer | pitch | guitar, bass | before the amp |
| `polysynth` | Poly Synth | pitch | guitar, bass | first in the lane on a clean DI; the heaviest golem-fx pedal (7–8 % of a core) |

`transient`, `ducker`, `tape` and `radio` join `role_blocks.drums`. Not done yet: a momentary footswitch (Ducker
`force`, Swell `fire`: the foot chip sends no release), values written from context (Bass DI `low_note`, Fuzz `pickup`,
Radio `mains`) and the latency re-sync when a preset changes a setup setting.

**Catalogue v52** (golem-fx 0.8, ef58874; the visuals and the presets synced at 189293e, which only adds AI-guide
rules) adds two more, golem-fx only, status `testing`, with their factory presets (14 + 5):

| Type | Name | Category | Roles | What golem must know |
|---|---|---|---|---|
| `guitar-organ` | Guitar Organ | pitch | guitar, bass | tonewheel organ from the DI, no MIDI (gfx-organ). First in the lane on a clean DI, never after a drive. The expert settings use the `organ` block's ids (drawbars `db16`…`db1`, `perc*`, `vibrato`); `leslie` (shown "Rotor") keeps the Organ's values `stop`/`slow`/`fast`, so a scene switches it the same way. New: the full registration arrives 90–170 ms after the pick, and a re-picked string can leave a ghost note at −12 to −17 dB. ~6 % of a core |
| `octafuzz` | Octafuzz | drive | guitar | transformer octave fuzz (gfx-octafuzz): gfx-fuzz's settings plus `octave`. Octave and Guitar Vol on the EXP. **~38 % of a core in mono**, one per lane; `pickup` and `input` should follow the lane's instrument, as for Fuzz (not written yet) |

golem-fx 0.8 also changes two existing blocks:

- **Dist** gains three circuits **at the end** of `circuit` (Discrete OD, Studio OD, Plexi Dist; 7 options), and two
  expert settings (`fat`, `contour`). The old circuits render bit for bit as in 0.7. Under REAPER an enum is written
  normalized, index/(n−1): the catalogue's 7 options and golem-fx-plugins.json's `n = 7` must ship **with** the 0.8
  plugin. With a 0.7 plugin, Booster Dist would play Blend OD, Blend OD would play Discrete OD, and MOSFET OD would
  play Plexi Dist.
- **Pitch** gains a bend (`bend`, `interval`, `rise`, `fall`, `curve`, `rest`; Golem Engine and golem-fx only, from the
  descriptor). `bend` is a gesture: it is never saved at on in a preset or a scene. Its momentary footswitch needs a
  release message, which the foot chip does not send yet; only the latched use works.

Their pedals have their own **Blackwork** finish (black lacquer, an engraved skull whose eyes light in the pedal's
colour; names in Pirata One, vendored with the other OFL fonts) — golem-fx d70807d, the maintainer's decision.

Shem is filed under **drive** (golem-fx proposed utility): a boost is looked for next to the drives.
**The key of a keyed gate is the lane's DI** (Met, and the golem-fx gate; `key: true` in the engine table), on both
engines, wherever the block sits in the lane:

- **REAPER** (`golem_rig.lua`): a track carrying one has 4 channels, 3/4 being the key (the plugin's aux pins). On the
  lane's input track, `golem_keytap.jsfx` at the head of the chain copies the input onto 3/4 (mono lane: channel 1 on
  both); on another track of the path (a branch, the merge), a **pre-FX** send from the input track lands on 3/4. The
  key never reaches the sound: the other sends stay on 1/2, and a folder child sends only 1/2 to its parent
  (`C_MAINSEND_NCH`). The key is part of the FX signature (the keytap appears on a rebuild).
- **Golem Engine** (`golem_watch.lua`, fork): the plan gives the block `key_input` (the card input of its path); the
  watcher adds the insert's sidechain (`Route:add_sidechain`) and connects it to that input; `dump` reports it.

Without a key (Windows, macOS, a plugin missing), Met reads its main input: nothing breaks.
Tests: `tests/test_rig_lua.py::test_la_cle_du_gate_entend_le_di_de_la_lane`, `tests/test_engine_ardour_plan.py`;
on a real engine, `tools/check-engine-ardour.py` (Met after the branches and the gate in a branch both key on the
card's input 1, measured 2026-11-13).
REAPER sees a newly installed VST3 only after a restart (its startup scan).

**Measured under REAPER on 2026-11-13** (the rack, golem-fx be2380b installed): the three blocks auditioned in one
lane are placed by their REAPER name; rig-check is clean, and `fxparams` reads the written values back normalized on
the plugin's ranges (Met Threshold −60 dB = 0.333, Emet Gain 20 % = 0.2, Shem Grind +6 dB = 0.5). Met shows 4 input
pins on a 2-channel track; before the key was routed, its key pins read silent channels and it stayed on the main input.

## 5. golem-fx's factory presets (golem-fx 0.2)

golem-fx researched and annotated about 400 factory presets for its pedals (golem-fx/presets/, exported COMPLETE in
`visuals/data/descriptors.json`). `tools/sync-golem-fx-presets.py` seeds them into
`library/block-presets/<type>/<id>.json`, one file per preset: golem.fm's sync reads those files, and its AI refers to a
preset as `<type>/<id>`. The id is stable forever. Rules decided with the maintainer on 2026-11-13:

- **A preset is the whole sound.** Loading one on a block golem-fx plays sets every setting: each starts from its
  default, then the preset on top. Nothing from the previous state survives (`page-designer.js` `onLoadPreset`).
- **A preset wins over a value golem pins at insert, except the type's identity.** `identity` in the engine table:
  reverb-plate is algo Plate, reverb-room is algo Room, wah (Cry Baby) is model GCB-95. Those settings are hidden from
  the sheet and never written; a preset that contradicts them is refused by the seed. The generic Reverb may play
  Spring, Chamber, Cloud… .
- **The rack's own factory presets stay.** golem-fx's new presets (`golem_fx: true`) are offered only where golem-fx
  plays the block, and their `default` wins over the rack's there; elsewhere, the rack's presets alone. An id the rack
  already had (eq `standard`…) takes golem-fx's version and stays offered everywhere (`golem_fx: false`).
- Params are written in the block's vocabulary (`golem_fx.preset_params`): the sheet's id, a list by its rank.
- No `vendor` / `twin_of`: golem.fm's prompts advise golem-fx blocks from the list of types itself.

`--check` says whether the files are current. The plugin table no longer carries the presets.

## 6. Open

- Only the Chorus has Custom switches and reference presets so far (golem-fx side).
- The pedals in the Add-block shelf and on `/live` still draw golem-fx's defaults, not the block's values.

Tests: `tests/test_golem_fx_sheet.py`, `tests/test_rig_lua.py::test_un_reglage_de_la_pedale_golem_fx_s_ecrit_sous_reaper`.

## 7. golem-fx 0.8.5 on the rack: what the seven pedals need

**CODED 2026-12-25**, not yet tried on the rig nor heard. From the "As coded" sections of the crates' READMEs.

- **What a preset or a scene never touches** (`bridge/golem_fx.never_in_preset`, one source): the Anti-Feedback's
  Fixed bank (`fix1_hz` … `fix6_w`, the room the player learned) and the gestures that write it (`learn`, `clear`);
  the Leveler's `target` and `output` (absolute levels, the lane's). The preset sync drops them from the complete
  export, a scene override of them is dropped at bake (`scene_bake._bake_block`), and the Designer keeps their current
  value when it loads a block preset (`preset_keeps` in `/api/effects`). golem-fx 0.8.6 will flag them in its
  descriptor (`never_in_preset: true`); the flag adds to the list.
- **`clear` pulsed after a recall** (`bridge/gfx_pulses.py`): 1 then 0, once the rig check has passed (never in the
  SETTLE window), only when the patch changed or an Anti-Feedback appeared — a scene change clears nothing. It goes
  through the EXP fast path (livemap + `set_fx_param`), the same on REAPER and the Golem Engine; REAPER's livemap now
  carries the booleans of golem-fx blocks.
- **Ring out** (`app/ringout.js`, `POST /api/gfx/ringout`): the button latches `learn` on the plugin (never stored);
  on REAPER the block meter loop reads the plugin's `liveN_*` meters by name (their displayed value) for 5 minutes,
  armed once. "Keep" copies the sticky notches (`liveN_kind` = 4) into free Fixed slots (cut 0 = free) in the order
  w, hz, cut, through the Designer's own edit path; "Forget room" sets every Fixed cut to 0. On the Golem Engine the
  latch works but the notches are not shown yet (its meter loop is not written).
- **EXP**: a Talkbox added takes the free block pedal on `talk`; a pedal on a range in Hz moves in octaves.
- **Arpeggiator**: follows the song's key when its harmony is Scale (`compile_rig._expand_pitch_harmony`).

- **Meters on the Golem Engine** (golem-engine `golem_watch.lua`, `METERS`): the `meters` command reads golem-fx
  meters by name (read-only VST3 parameters, plain values) and the route's peak into `presets/.meters.json` at
  10 Hz, armed once for up to 10 minutes; `/api/meters/read` reads that file under the Golem Engine. Needs an
  engine build that carries it: an older one ignores the command (the panels then show no meters).
- **The Leveler's panel** (`app/leveler-learn.js`): `ride` as a fader around 0 dB, `state` as a Ride / Idle light,
  `loud`; **Learn target** reads `loud` over 5 s of `state` = 1 (pauses not counted) and writes `target`, kept in
  the parameter's range. `output` is never written.
- **The step grid** (`app/step-grid.js`, `app/step-grid-model.mjs`) in the expert group that holds `pattern`:
  Arp (values ±24 st, Gate / Tie / Accent), Seq Filter (±48 st, Fire / Accent / Slide), Killswitch (Gate /
  Accent, no values). Tap a column number to make it the last step; drag a column for its value; the `step` meter
  lights the sounding column. The Arp's grid is greyed until its figure is Custom ("Play these steps").
- **Gestures on a footswitch** (`foot_gesture`, `bridge/gfx_gestures.py`, docs/preset-format.md): the switch holds
  the gesture while down when it sends releases, toggles it when it does not (today's UnO2 stomps), and a tap on
  the screen toggles it. The block's MIDI assign tab offers the pedal's gestures next to On / off.

**Not done:**
- A switch that sends releases needs the pedalboard intent to declare it `gestures` and the chip reflashed:
  until then every gesture toggles.
- Nothing above has been tried on the rig or heard: the meters, the panels and the gestures were checked by tests
  and headless renders only.

Tests: `tests/test_gfx_preset_never.py`, `tests/test_gfx_pulses.py`, `tests/test_gfx_step2.py`,
`app/ringout-model.test.mjs`.
