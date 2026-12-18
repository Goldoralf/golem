# `bars.json` — the bar map of a backing

> **Status: CODED** — the format golem.fm delivers for a backing (the real time of every bar and beat on the
> stems timeline), and what the rack does with it: `bridge/bars.py`, the arrangement plan, the song click.
> §6 (the project tempo follows the map, one tempo per section) is **CODED on REAPER and on Golem Engine**
> (2026-12-09). Measured on the rig on both engines: on REAPER the markers are laid and the transport changes tempo at
> the section; on Golem Engine the song click plays the real beats (1.5 then 2 beats a second across a 90 → 120
> boundary), each section's tempo is pushed about 30 ms after its boundary, and the unload gives the preset's tempo
> back. Not judged by ear.

Related: [`arrangement.md`](arrangement.md) §4 (the clock) · [`golemfm-protocol.md`](golemfm-protocol.md)
(the route and when it is pulled) · [`golem-format.md`](golem-format.md) (`sync/bars.json` inside a `.golem`).

A band that records without a click has no single tempo. At a fixed BPM, the click drifts off the stems
and section changes land early or late. The bar map gives the **real** instant of each bar, so the rack
can:

1. start each **section** of the arrangement on its real bar: a section that begins at bar 9 starts when
   the backing transport reaches `bars[8].ms`, not after "8 bars × 60/bpm × 4";
2. play the **click** on the real beats, as a generated MIDI item that plays with the stems (it follows
   pause and rewind at the sample);
3. give the song **length** in bars (the timeline header "108/108 bars").

Doctrine: golem.fm produces, the rack validates, stores and executes. An invalid map is rejected
**whole**: never half a map. The rack then falls back to the sheet tempo.

## 1. Transport and storage

- **The rack pulls**: `GET /api/ext/songs/{slug}/bars` with the device token (`bars.fetch`). 404 = no map
  (normal); a local map that no longer exists upstream is removed. An invalid answer never overwrites a
  valid local map.
- **When**: at the end of the stem download, then whenever the catalogue (`GET /api/ext/songs`)
  announces a `bars_rev` different from the local file's `rev` (`bars.refresh_async`, called from
  `golemfm.py`). A catalogue without `bars_rev` changes nothing.
- **Where**: `assets/backing/<slug>/bars.json` (old cache), or `sync/bars.json` inside the song folder
  of a `.golem` (key = song id, `bars.path`). Everything is local: golem.fm can be off on the night.
- Subscribers (`bars.listeners`) are told when a map arrives, changes or disappears: the **loaded**
  backing is reloaded (outside playback) so the click beats are laid again.

## 2. Schema (version 1)

```json
{
  "version": 1,
  "slug": "artist_song",
  "rev": "a3f9…",
  "source": "aligned",
  "end_ms": 297893,
  "bars": [
    { "bar": 1, "ms": 290,  "num": 4, "den": 4, "confirmed": true,  "beats": [290, 980, 1665, 2350], "beats_source": "detected" },
    { "bar": 2, "ms": 3017, "num": 2, "den": 4, "confirmed": true,  "beats": [3017, 3733] },
    { "bar": 3, "ms": 4449, "num": 4, "den": 4, "confirmed": false }
  ],
  "sections": [ { "bar": 1, "label": "Intro" }, { "bar": 9, "label": "Intro (dist)" } ]
}
```

| Field | Type | Rule (checked by `bars.validate`) |
|---|---|---|
| `version` | int | must be `1`. An unknown version is refused (no silent best effort). |
| `slug` | string | must equal the backing's golem.fm slug. Inside a `.golem` it may be absent (the export filter removes it); if present it must match. |
| `rev` | string | changes at every re-alignment; this is what the catalogue's `bars_rev` announces. A map is never rewritten silently. |
| `source` | string | `aligned` · `manual` · `songsterr` · `algo`. Informative: shown, never used to sort. |
| `end_ms` | number | end of the song (end of the last bar), after the last `ms`. Without it, the last bar's length is guessed. |
| `bars` | array | **one entry per bar played**, in play order, repeats **unrolled**. Not empty. |
| `bars[].bar` | int | **1-based and contiguous**. Bar 1 = the first downbeat of the score, and also bar 1 of the arrangement. A pickup is a bar of its own (its own short meter, e.g. 1/4). There is no bar 0. |
| `bars[].ms` | number | the instant of the bar's first beat, in ms on the **stems timeline** (0 = first sample of the stems). The **attack**, with no display anticipation. Strictly increasing. |
| `bars[].num` / `den` | int > 0 | the meter of **this** bar. Always present (nothing is assumed 4/4). |
| `bars[].confirmed` | bool | placed or checked by a human ear. The rack shows the share of confirmed bars. |
| `bars[].beats` | number[] | optional: the instant of each beat; exactly `num` entries, the first equal to `ms`, strictly increasing, and before the next bar's `ms` (or `end_ms`). |
| `bars[].beats_source` | string | `detected` (found on the stems) · `interpolated` (spread evenly in the bar). Counted by `bars.stats` and said on screen. |
| `sections` | array | optional, informative `{bar, label}`. Not used to play (the parts stay those of the arrangement). |

Unknown fields are tolerated and ignored (forward compatibility). Only `version` breaks.

golem.fm guarantees that the timeline is that of the stems it delivered: if the stems change, the map
gets a new `rev` at the same time.

## 3. What the rack does — absent, partial, invalid

| Case | The rack |
|---|---|
| No `bars.json` (404, not downloaded yet) | sheet BPM; the arrangement follows the backing transport. The Songs page says "stems ✓ · no bar map" and, under Click, "constant N BPM". |
| Invalid | rejected whole, logged once per file version (`bars.load`), then as "absent". |
| Bars without `beats` | section changes are fine (only `ms` counts). The click gets beats spread evenly in the bar (`bars.ticks`), and the screen says "N bars approximated". |
| The arrangement counts more bars than the map | beyond the last bar, the last bar's length is extended (`bars.time_of`). |
| The meter differs between the map and the arrangement on a bar | the map wins for **time**. |

The map is used only when the backing **starts with the song** (`starts.backing` is not `false`): it
describes the backing's timeline, nothing else ([`arrangement.md`](arrangement.md) §4).

## 4. Code

- `bridge/bars.py`: `validate`, `load` (cached on mtime), `slug_of(preset)` / `for_preset`, `time_of(doc,
  bar, beat)` (a beat without `beats` is placed evenly), `ticks(doc)` → `[(ms, accent)]` (accent on the
  first beat of the bar), `stats(doc)`, `write_ticks(slug)`, `fetch`, `refresh_async`.
- **Sections and markers**: `arrangement.plan(preset, bars)` and `arrangement.sample_marks(preset, bars)`.
- **Screen**: `GET /api/backing/bars/{slug}` (`routes_backing.py`) returns the stats. The "When the song
  starts" row shows "stems ✓ · bar map N bars" under Backing and "on the song's beats · N bars
  approximated" under Click; the song length in bars comes from the map.

## 5. The song click

- `backing.load` writes `.ticks.txt` next to the stems (one line per beat: `ms accent`, `bars.write_ticks`).
- `golem_backing.lua` lays a MIDI item on the **Click** track at position 0, tagged `P_EXT:golem =
  golem_songclick` (removed at the next load). Notes 76/77 on **channel 16**. The item source is frozen at
  one tempo T, the project's average tempo over the item when it is created; the notes' PPQ is computed at that
  same T, never through the project's tempo map, so the source lasts exactly as long as the item. `B_LOOPSRC` = 0, and
  `I_RECMONITEMS` = 1 on the Click track so the item plays during a take. If the Click track does not exist
  yet, the beats are kept and laid as soon as it does; the number of beats really laid is published as
  `songclick` in `.backing.json`.
- **Accent groups** (3+2+2, 2026-10-15). The bar map has no groups: they belong to the arrangement section. The
  note **velocity** carries the beat's index in its bar + 1 (1–99; `golem_backing.songclick_parse` counts from
  each accent-1 line); velocity 100 = unknown index (items laid before this change, or beats before the first
  downbeat of the file), and the JSFX then counts from the last note 76. The bridge pushes each section's meter
  in song mode too (`app._arr_click_meter`), so the JSFX has the group mask (`gmask`): a note 77 whose index
  starts a group sounds as a group start (800 Hz, full level), like the free-running click. The `.ticks.txt`
  format is unchanged.
- `golem_click.jsfx` slider `song` ("Song click (beats of the backing)"): when on and the transport plays,
  the JSFX plays those notes instead of its own counter, and never both sources at once. It is silent while
  paused.
- The bridge sets `song` mode only if the song's backing is the one loaded, the arrangement holds a bar map,
  and `songclick` > 0 (`app._song_click_ready`); otherwise the click keeps a fixed tempo (wrong, but it
  sounds). The mode is set from the count-in on, so the first notes are never missed. **Every** `click`
  command carries `song` (`app._click_cmd`): `golem_click.lua` keeps the last value of an absent field, and a
  stale `song: true` would leave the click waiting for notes that do not exist.

## 6. The project tempo follows the map (one tempo per section)

Decision of 2026-12-09: a song may change tempo **per section** (no ramps). It is expressed **only** in this map, as
the real time of each bar: golem.fm writes the bars of each part at that part's tempo. No `tempo_map` field exists;
`sheet.bpm` stays the song's tempo for display and as the fallback.

- **Segments** (`bars.tempo_segments`): the map's `sections` cut the song (no `sections` = one segment, the whole
  song). A segment's tempo is its real duration over its quarter notes (a 7/8 bar counts 3.5), so it is exact for a
  map built at the parts' tempos (`source: manual`) and the section's average for a band playing without a click.
  Neighbouring segments within 0.05 BPM merge. The first segment starts at 0 s, not at bar 1: a pickup already plays
  at the intro's tempo.
- **Transport**: `backing.load` writes `.tempo.txt` next to the stems (one line per segment, `seconds bpm`,
  `bars.write_tempo`) and sends it as `tempo`. `golem_backing.lua` (`load_tempomap`) lays one REAPER tempo marker
  per line, then sets ProjExtState `golem/tempomap` = `1`. The transport then changes tempo by itself, at the
  sample, as each section starts: synced delays, the drum machine, the looper and the MIDI clock read the project
  tempo. A load without `tempo`, and the unload, remove the markers (`clear_tempomap`).
- **A recall or a scene does not overwrite it**: while `golem/tempomap` is `1`, `golem_rig.lua` (`set_project_bpm`)
  records the tempo it would have set in `golem/want_bpm` and leaves the project tempo alone. Every section of an
  arrangement changes scene, so without this guard the first scene would erase the map. `clear_tempomap` gives
  `want_bpm` back to the project.
- **Nothing timed in seconds moves**: stem items are forced to time base TIME (`C_BEATATTACHMODE` 0, `load_stem`);
  the song click's source is frozen at a fixed tempo (§5).
- **Count-in**: `arrangement.count_in_seconds(preset, bars)` counts at the first segment's tempo (the project's tempo
  at 0 s, so the click that counts in plays at that tempo). Starting from a section (rehearsal page) already used the
  section's real bar length.
- **Takes**: `golem_perfrec.write_midi_file` writes the tempo at the take's start, then one tempo event at each
  marker the take crosses, at its place in ticks: a keyboard's MIDI stays on its notes after a tempo change. The
  markers are read when the take **starts** (`rec_tempo`), not at the end.
- **The looper is cut** (decision of the maintainer, 2026-12-09): a loop has the length of the tempo it was recorded at; when
  the song enters a section with another tempo, `bridge/tempo_watch.py` (fed by the backing's position) stops the
  loops that play — nothing is erased, a tap plays them again — and erases a loop still being recorded. A new loop
  takes the current section's tempo (`app._looper_timing`). Bridge side: the same on both engines.

### 6.1 On Golem Engine (Ardour)

The session is in **beat time**, and Ardour cannot switch a placed region to audio time from Lua: a TempoMap that
changes during the song would change the stems' length in samples and cut them. So the engine does it another way
(the maintainer, 2026-12-09, "push per section"):

- **The TempoMap stays fixed during a song**, at the first section's tempo, set **before** the stems are placed
  (`SONGTEMPO.load` in `golem_watch.lua`). A recall or a scene records its tempo (`SONGTEMPO.want`) without setting it;
  the unload gives it back.
- **Each section pushes its tempo** when the transport enters it (`SONGTEMPO.follow`, every watcher tick, ~30 ms): free
  click, MIDI clock, drum machine and arpeggiator. A few milliseconds late, not at the sample.
- **The song click** (§5) is played by the `golem Click` DSP: the watcher writes the real beats into its shared memory
  (`CLICK.song_load`, two integers per beat: sample position, index in the bar), the DSP plays them on the transport's
  position, ahead by the output latency. A session's stored copy of an older click script is replaced
  (`ensure_click`). `songclick` in `.backing.json` is the number of beats really written.
- **Takes**: the watcher reads the map when the take starts (`REC.tempo`, in session samples) and puts it in the take
  manifest; `take_finalize.write_midi` counts ticks on it and writes one tempo event per section.
- **Not following on Golem Engine**: synced delays and tremolos read Ardour's TempoMap, so they stay at the first
  section's tempo for the whole song. Making them follow needs the stems in audio time, a C++ change in the engine.

Not measured on the rig yet: what a tempo change during playback does to a synced delay (its time jumps), the drum
machine (it changes speed but does not re-phase on the bar) and the MIDI clock, by ear; the looper cut; a take's
MIDI; the recall guard during a song (unit tests only: the rig's preset has no backing, so a recall unloads it).
