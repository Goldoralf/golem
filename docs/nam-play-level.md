# The played level of an amp capture

**Status: CODED (2026-12-20).** Guitar lanes only. Bass is left as it was: see "Not done".

## The problem

The NAM plugin brings every capture to −18 LUFS from `metadata.loudness`. That value is measured at training time with a
signal much hotter than a guitar.

- A **saturated** capture outputs the same level whatever it is fed.
- A **nearly linear** capture loses the whole gap. A clean Fender Twin (`metadata.gain` 0.01) played with a real DI sat
  **20 to 23 dB under** the distortions.

The store patches made this obvious. Raph tested them on 2026-12-20 and reported "on n'entend rien des sons clairs" on
eight patches out of fourteen.

These are the levels with the rack's crunch DI, rendered through the real plugin:

| Capture | `gain` | Played level | Correction |
|---|---|---|---|
| Fender Twin (Tim R, Vibrato Bright) | 0.01 | −41.2 LUFS | +23.2 dB |
| Roland JC-120 | — | −34.2 | +16.2 |
| Soldano SLO 100, Normal clean | 0.18 | −29.6 | +11.6 |
| Fender Deluxe Reverb '65 RI, clean | 0.42 | −20.5 | +2.5 |
| Marshall JCM800 2203 | 0.78 | −17.5 | −0.5 |
| EVH 5150 III | 0.84 | −18.6 | +0.6 |
| Diezel VH4 | 0.44 | −14.8 | −3.2 |

## What the compile does

`bridge/compile_rig.py` (`_play_level_trims`) handles every `amp` and `amp-nam` block of a guitar lane:

1. It adds `−18 − played level` to the block's `output`.
2. Past the knob's travel (±20 dB), the rest goes into the `level` of the cab that follows. That `level` is capped at
   ±6 dB, the x42 convolver's bound.
3. It writes the measured value to the rig plan as `_played`, for tracing.

The result: every head plays at −18 LUFS with a real guitar. The patch's own `output` stays the musician's offset from
there.

`bridge/nam_play_level.py` measures the played level:

- It plays the role's reference DI (`library/di-refs/guitar/crunch.flac`) through the real NAM LV2, offline, with
  `tools/core_render_lv2.c`. This is the host of `check-core-parity`, compiled once into `~/.cache/golem/nam-play/`.
- It reads the integrated loudness with ffmpeg.
- One capture costs 0.2 s, once. The value is cached in `presets/.nam-play-levels.json` (local state), keyed by file,
  date and size.

There is no correction, and the capture plays as before, when the measurement is impossible:

- no C compiler;
- no NAM LV2 plugin, which is the case under REAPER on Windows and macOS;
- no ffmpeg;
- a lane role with no reference DI;
- `GOLEM_NAM_PLAY_LEVEL=0`, which the test suite sets.

## Documents tuned by ear

A document balanced by ear before this change must keep its sound. `tools/keep-nam-levels.py --played` writes the
inverse trim into each head's `output`, in the base and in scene or state overrides, so the compile gives back exactly
the old level.

- `--kept` covers every document already kept once in `presets/.nam-levels-kept.json`: the ones tuned by ear.
- On Raph's rack this covered 35 documents (Cherub Rock, Sexy Chocolat, RATM, Steve Vai, the Deftones patches…). The
  Cherub Rock render measured identical before and after, to the tenth of a dB.
- Factory content and store patches take the new level.
- Another rack with documents tuned by ear runs `tools/keep-nam-levels.py --played --kept --apply` once.

## Not done

- **Bass.** The bass DI is 5 dB quieter than the guitar DI. Every Ampeg SVT would come up by about 7 dB, which changes
  the band balance of every song. That is a separate decision.
- **Windows and macOS under REAPER.** No offline host there, so no correction. A table of played levels measured on
  Linux and shipped with the tones would cover them.
- **Captures downloaded later.** They are measured at their first compile, which adds 0.2 s to the first recall.
