# Sound libraries bought on golem.fm: kits, grooves and samples on the rack

> **Status: CODED** (2026-12-03) — rack side of the golem.fm store's sound libraries (sample packs, drum kits,
> MIDI grooves, golem-fm commit 8dba634a). Asked by the golem-fm session; the maintainer approved it the same day.
> Lots 1 to 6 (§8) are coded in `bridge/store_lib.py`. Not coded: the kit picker's "get it on golem.fm" line (§5).
> Never run against a real golem.fm pack yet: golem.fm sends no `install` for a `sampleset` today.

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
| `bars`, `sig` | `nature: "groove"` | Bar count and time signature `"4/4"`. `bars` is kept in the groove index; `sig` is not read — the rack reads the meter in the SMF (`grooves.analyze`). |
| `remap` | `nature: "groove"` | `{note: note}` when the creator's file is not General MIDI, as in `groove-install`. |

Two more pack-level fields:

- `doc.extra.store.license`: `"play-record"` or the name of another licence. The rack copies it onto
  every object it builds (§6).
- `doc.extra.store.kit_hint` (optional): the name of the pack's kit a groove was written for. When a kit of
  that name is built from the same pack, its id becomes the groove's suggested kit.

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
| `kit` | one rack kit per `kit` name, `engine: "sfz"`, id `drums-store-<slug>-<kit>` | `library/sfz/store-<slug>-<kit>/` | The rack writes `kit.sfz` from the files (§2.2–2.3), already in General MIDI (`store_lib.write_kit_sfz`, the same slot rule as the SFZ import: `kit_import._gm_moves`). A piece also fills the GM slots it can stand in for (`GM_FALLBACK`). It needs no `kit-gm.sfz` and no safety net. The kit file carries `notes`, `notes_note`, `gm_rev`, `imported: {from: "store:<uid>", dir, …}` and `store` (§6). Several bases for one piece (`snare a`, `snare b`): the most "acoustic" keeps the piece (`_variant_score`), the others go to free notes and are named. |
| `kit` + a `.sfz` written by the creator in the same folder | the same kit, from the creator's SFZ | same | The existing SFZ import (drums-kit.md §8, `kit_import.read` / `install`), GM rewrite included. The creator's SFZ wins over §2.2–2.3. An SFZ whose `#include`, `sample=` or `default_path` leaves the pack builds **no** kit: skipped with its reason (security audit 2026-12-03, R2). |
| `groove` | a rack groove, id from `"<pack title> <file name>"` | `library/grooves/<id>.mid` + the groove index | `grooves.install(name, data, use, pack=<title>, mapping=remap, meta={tempo: bpm, bars, kit, genre})`. The file is GM on channel 10. **An id already taken is never overwritten**: that groove is skipped with its reason (a user's `rock.mid` survives a store `rock.mid`). |
| `oneshot`, `loop` | samples for the Sample block, plus a sample set `store-<slug>` (`origin: "store"`) | `assets/samples/store/<slug>/` | The sample list walks subfolders, so they show; the aggregated sync pack `local:samples` reads only the folder's root, so they never go back (§5). The pack's order is the cycle order on the foot. |
| `padkit` (announced by golem.fm 2026-12-03, not sent yet; coded) | a pad kit (`rs5k`) | `library/kits/` + `assets/samples/` | A creator's `.golemkit` (§7) inside the `sampleset`: the same import as the `kit-install` job (`kits.import_kit`). If golem.fm sends it as its own pack `kind: "kit"` instead, `kit-install` already handles it. |
| `midi` (not drums) | not installed in this version | — | No rack object plays a melodic MIDI file yet. The ack lists it as skipped, with the reason. |
| `demo` | never installed | — | The audio golem.fm plays on its store page. |

Answer to question 2: **a store groove becomes an ordinary rack groove**, with no `groovepack`. The rack
installs it from the `sampleset`. golem.fm should not also list it as a separate `kind: "groove"`
library item. If it does, it shows twice on golem.fm, and the rack keeps whichever was installed last.

## 4. The job

The existing `install` with the pack's `uid` (`tones_jobs._install`) gets a `sampleset` branch:

1. Download every asset, one after the other, into `library/.import/store-<slug>/` (removed at the end,
   whatever happens). The rack chooses the paths of §3: `extra.rel` is ignored for a `sampleset`, and each
   component of `path` is cleaned (no `..`, never absolute, at most 100 characters, a Windows reserved name such as `CON` or `NUL.wav` gets a `_` prefix — security audit 2026-12-03, R7); a file whose name or folder the disk refuses is skipped alone.
2. Build the kits, grooves and samples (§3). The build tolerates partial packs: a file that is
   unreadable, has the wrong rate or is not a valid SMF is skipped with its reason, and the rest goes on.
3. Ack:
   `{kits: [{id, name, pieces, layers, unrecognised: [...]}], grooves: [{id, name}], samples: n,
   sample_set?, skipped: [{file, reason}]}`.

Refused while a take is recording ("a take is recording — install it after the take"): the build measures
files and writes hundreds of MB. What each pack built is written to **`library/.store.json`**
(`store_lib.installed()`: `{uid: {title, slug, license, creator, at, kits, grooves, samples, sample_set}}`),
the one source the sync, the take and the trash read.

A reinstall rebuilds from scratch: same ids, files replaced.

Delete: a `local:store-lib-*` pack moved to the trash on golem.fm deletes, on the next sync, the kits,
grooves, samples and sample set it built (`store_lib.reconcile`). When the registry is not empty, each sync
reads `/api/ext/tones/manifest?trashed=1`, and only a pack listed with **`trashed: true`** is deleted: a
pack missing from the manifest (another account paired, a cut answer) touches nothing. The deletion is
refused while a take is recording and is tried again at the next sync.

The other Library kinds with no branch on the rack (`groovepack`, `beat`: `tones_jobs.NOT_TONES`) are
refused before any download. Before lot 1, `_install` put them into the tones catalog as if they were
amps.

## 5. What goes back to golem.fm

- **No card and no re-upload.** `tones_sync` sends the card of an imported kit (drums-kit.md §8). A
  kit, groove or sample built from the store is skipped, as a loan is (library-loans.md): golem.fm
  already holds the pack (`store_lib.filter_packs`, after the loans' filter: `local:kit-<id>` and
  `local:groove-<id>` are dropped, with their blobs). The rig-manifest names the pack instead:
  `store: [{pack, kits, grooves, samples: n}]`.
- **A shared preset** (`preset_export`, used by the Store and band patches) carries the reference to a
  store kit or groove, never its files: the same filter runs before its dependencies are resolved. A store
  object it needs is in `unresolved` with `reason: "store"` and `store: {pack, license}`, and the export
  lists them in `store: [{kind, id, store}]`. Before this, the `.mid` of a store groove would have left as
  a dependency of a shared preset.
- **Not coded**: the recipient's kit picker saying "store kit — get it on golem.fm". Today a store kit the
  recipient does not have is simply an unknown kit.

## 6. The licence travels with the sound (question 4)

Every rack object built from the store carries
`store: {pack: "local:store-lib-<slug>", license: "<doc.extra.store.license>", creator}`.

At the end of a take, its manifest (`take.json`, `monitors._write_take_manifest`) gets
`content: [{kind: "kit"|"groove"|"sample", id, store: {pack, license}}]` (`store_lib.take_content`). It
lists the store objects used by the preset of the REC and by every preset recalled during the take
(`marks[]`), read in the **whole** preset (blocks, scenes, the drum machine's grooves). `[]` = checked,
none; `null` = could not be read (logged). take.json is already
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

All CODED on 2026-12-03 (`tests/test_store_sampleset_guard.py`, `tests/test_store_libraries.py`):

1. The `sampleset` branch in `_install`, and the guard against the tones catalog.
2. Kits from loose files (§2.2–2.3): SFZ writer, levels measured.
3. Grooves, samples and pad kits (§3); ack and skips.
4. No card or re-upload for store objects, the `store` entry in the rig-manifest, and the preset export
   filter (§5).
5. `content[]` in take.json (§6).
6. Deletion of a pack moved to the trash (§4).

Tests never touch the rack's registry (`tests/conftest.py` points `store_lib.REG` at a temporary file).
