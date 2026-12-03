# Sound libraries bought on golem.fm: kits, grooves and samples on the rack

> **Status: FIXED, lot 1 CODED** (2026-12-03) — rack side of the golem.fm store's sound libraries (sample packs,
> drum kits, MIDI grooves, golem-fm commit 8dba634a). Asked by the golem-fm session; the maintainer approved it
> the same day. Lot 1 (§8: the guard) is coded; lots 2 to 6 are not. Settles what golem.fm sends and what the
> rack builds.

Related references: [drums-kit.md](drums-kit.md) §4 (rack kits) and §8 (importing a kit, General MIDI),
[drums-library.md](drums-library.md), [library-loans.md](library-loans.md) (provenance of what
someone else owns), [golemfm-protocol.md](golemfm-protocol.md).

## 1. The rule: golem.fm sends files and facts, the rack builds the instrument

golem.fm installs ONE pack `local:store-lib-<slug>`, `kind: "sampleset"`, whose `doc.assets[]` are the
creator's original files. **The rack turns that pack into rack objects itself.** golem.fm does not write
rack kit files.

The reasons:

- The rack kit format is internal and still moves (`notes`, `gm_rev`, `fallback`, engine per OS). A
  second writer on golem.fm would drift from it.
- Everything a kit needs is already on the rack:
  - the piece vocabulary (`drumkits.ELEMENTS`);
  - piece recognition from names (`kit_import.guess_element`);
  - the General MIDI table and its fallbacks (`GM_NOTES`, `GM_FALLBACK`);
  - the SFZ import with its GM rewrite (drums-kit.md §8.1);
  - sfizz on every OS.
- Only the rack can measure what it plays: sample rate, levels, whether the engine is present here.

## 2. What the rack needs in `assets[]`

The fields golem.fm already sends are enough to start: `{sha256, filename, path, size, nature, bpm, key}`.
Four OPTIONAL fields make a kit exact rather than guessed:

| field | for | meaning |
|---|---|---|
| `kit` | `nature: "kit"` | The kit's name. Default: the first component of `path` (`<Kit name>/<piece>.wav`). Two kits in one pack = two names. |
| `piece` | `nature: "kit"` | The element, in the rack's vocabulary (list in §2.1). Set by the creator at publication. When present, it wins over the rack's guess. |
| `use` | `nature: "groove"` | `loop` · `oneshot` · `fill` · `intro` · `end` (`grooves.USES`). |
| `bars`, `sig` | `nature: "groove"` | Bar count and time signature `"4/4"`. When absent, the rack reads them in the SMF. |

Two more pack-level fields:

- `doc.extra.store.license`: `"play-record"` or the name of another licence. The rack copies it onto
  every object it builds (§6).
- `doc.extra.store.kit_hint` (optional): the name of the pack's kit a groove was written for.

### 2.1 Piece vocabulary (`drumkits.ELEMENTS`)

`kick`, `snare`, `snare-rim`, `snare-xstick`, `hh-closed`, `hh-closed-edge`, `hh-open`, `hh-open-edge`,
`hh-half`, `hh-pedal`, `hh-splash`, `tom1`…`tom4` and `tom1-rim`…`tom4-rim`, `ride`, `ride-edge`,
`ride-bell`, `crash1`, `crash2` (+ `-edge`), `china`, `splash`, `aux1`…

golem.fm can show this list to the creator as a dropdown per file. The source of truth is
`bridge/drumkits.py` `ELEMENTS`: read it there rather than copy it, because it can grow.

### 2.2 Names the rack recognises when `piece` is absent

`guess_element` reads words in the file name, case-insensitive, separators ignored. Examples:

- `kick`, `bd`, `bass drum` → `kick`;
- `snare` / `sd` / `snr` → `snare`, with `rim` → `snare-rim`, `xstick` / `side stick` / `cross` →
  `snare-xstick`;
- `hh` / `hat` / `hihat` with `pedal` / `foot`, `open`, `half`, `edge`;
- `tom1`…`tom4`, `floor` (→ 3), `high` / `mid` / `low`;
- `ride` (+ `bell` / `edge`), `crash1` / `crash2`, `china`, `splash`;
- `clap`, `cowbell`, `tamb`, `perc` → `aux1`.

A file that is not recognised is never guessed. It goes to a free note outside the GM range 35..81,
and its name is listed in the kit's `notes_note`, exactly as in an SFZ import.

### 2.3 Velocity layers and round robins: measured, not read

The files of one piece are grouped by name once the layer and round-robin marks are removed:

- layer marks: `_v1`, `_vel3`, `_pp` / `_p` / `_mf` / `_f` / `_ff`, `_soft` / `_med` / `_hard`;
- round-robin marks: `_rr2`.

The rack then **orders the layers by their measured peak level**, not by the number in the name: some
packs put `v1` as the softest layer, others as the loudest. The velocity range 1..127 is split evenly
between the layers. Round robins of the same layer become `seq_length` / `seq_position`.

## 3. What the rack builds, per `nature`

| `nature` | becomes | where | how |
|---|---|---|---|
| `kit` | one rack kit per `kit` name, `engine: "sfz"` | `library/sfz/store-<slug>-<kit>/` | The rack writes `kit.sfz` from the files (§2.2–2.3), already in General MIDI. It needs no `kit-gm.sfz` and no safety net. The kit file carries `notes`, `notes_note`, `imported: {from: "store", …}` and `store` (§6). |
| `kit` + a `.sfz` written by the creator in the same folder | the same kit, from the creator's SFZ | same | The existing SFZ import (drums-kit.md §8, `kit_import.read` / `install`), GM rewrite included. The creator's SFZ wins over §2.2–2.3. |
| `groove` | a rack groove | `library/grooves/<id>.mid` + the groove index | `grooves.install(name, data, use, pack=<slug>, meta={tempo, bars, kit})`. The file is GM on channel 10. A creator's own numbering comes as a `remap` `{note: note}`, as in `groove-install`. |
| `oneshot`, `loop` | samples for the Sample block | `assets/samples/store-<slug>/` | The same placement as the `sample-pack` job. The pack's order is the cycle order on the foot. |
| `padkit` (announced by golem.fm 2026-12-03, not sent yet) | a pad kit (`rs5k`) | `library/kits/` + `assets/samples/` | A creator's `.golemkit` (§7) inside the `sampleset`: the same import as the `kit-install` job (`kits.import_kit`). If golem.fm sends it as its own pack `kind: "kit"` instead, `kit-install` already handles it. |
| `midi` (not drums) | not installed in this version | — | No rack object plays a melodic MIDI file yet. The ack lists it as skipped, with the reason. |
| `demo` | never installed | — | The audio golem.fm plays on its store page. |

Answer to question 2: **a store groove becomes an ordinary rack groove**, with no `groovepack`. The rack
installs it from the `sampleset`. golem.fm should not also list it as a separate `kind: "groove"`
library item. If it does, it shows twice on golem.fm, and the rack keeps whichever was installed last.

## 4. The job

The existing `install` with the pack's `uid` (`tones_jobs._install`) gets a `sampleset` branch:

1. Download every asset, in parallel as today. The rack chooses the paths of §3: `extra.rel` is ignored
   for a `sampleset`.
2. Build the kits, grooves and samples (§3). The build tolerates partial packs: a file that is
   unreadable, has the wrong rate or is not a valid SMF is skipped with its reason, and the rest goes on.
3. Ack:
   `{kits: [{id, name, pieces, layers, unrecognised: [...]}], grooves: [{id, name}], samples: n,
   skipped: [{file, reason}]}`.

A reinstall rebuilds from scratch: same ids, files replaced.

Delete: a `local:store-lib-*` pack moved to the trash on golem.fm deletes, on the next sync, the kits,
grooves and samples it built. The kit file names its pack (`store.pack`). The deletion is refused while
a take is recording.

**Until lots 2 and 3 are coded**, `install` of a `sampleset` is refused before any download, with "this
golem version cannot install it yet — nothing installed" (`tones_jobs._install_sampleset`, lot 1). The
other Library kinds with no branch on the rack (`groovepack`, `beat`: `tones_jobs.NOT_TONES`) are
refused the same way. Before lot 1, `_install` put them into the tones catalog as if they were amps.

## 5. What goes back to golem.fm

- **No card and no re-upload.** `tones_sync` sends the card of an imported kit (drums-kit.md §8). A
  kit, groove or sample built from the store is skipped, as a loan is (library-loans.md): golem.fm
  already holds the pack. The rig-manifest names the pack instead: `store: [{pack, kits, grooves,
  samples}]`.
- **A shared preset** (`.golem`, a band's patch) carries the reference to a store kit or groove, never
  its files. A recipient who did not buy it sees the block as unavailable: "store kit — get it on
  golem.fm". The kit-picker list says the same thing (`kits.availability` → `unavailable_why: "store"`).

## 6. The licence travels with the sound (question 4)

Every rack object built from the store carries
`store: {pack: "local:store-lib-<slug>", license: "<doc.extra.store.license>", creator}`.

At REC, the take's manifest (`take.json`) gets
`content: [{kind: "kit"|"groove"|"sample", id, store: {pack, license}}]`. It lists the store objects
the take's preset uses, and the grooves the drum machine played during the take. take.json is already
uploaded with the take (`kind: "meta"`). golem.fm can therefore refuse to **publish** stems or MIDI
from a take whose `content[]` names a `"play-record"` licence. The rack does not decide that: it states
the fact.

Takes from before this change have no `content[]`. The absence of the field means "unknown", not
"clean".

## 7. Question 3: the `.golemkit` format

`.golemkit` (`golemkit: 1`: a zip holding `kit.json` and `samples/`) is **stable, but it is a pad-kit
format** (`rs5k`). It has up to 16 pads, one sample each, and modes `gate` / `oneshot` / `toggle`.
It has no velocity layers, round robins or articulations. golem.fm can accept it at publication **for
pad kits**: it goes through the existing `kit-install` job.

For a drum kit, the creator deposits:

- a folder of WAV / AIFF / FLAC files named as in §2.2, with the per-file `piece` set on golem.fm; or
- the same folder **with its own `.sfz`**: the most exact form, and the rack imports it as it stands.

A rack drum-kit export format is not proposed here.

## 8. Lots (rack)

1. The `sampleset` branch in `_install`, and the guard against the tones catalog. **CODED 2026-12-03**
   (`tests/test_store_sampleset_guard.py`).
2. Kits from loose files (§2.2–2.3): SFZ writer, levels measured, unit tests on fixture packs.
3. Grooves and samples (§3); ack and skips.
4. No card or re-upload for store objects, and the `store` entry in the rig-manifest (§5).
5. `content[]` in take.json (§6).
6. Deletion of a pack moved to the trash (§4).

Lot 1 comes first and stands alone.
