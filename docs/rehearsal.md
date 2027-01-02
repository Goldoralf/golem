# Rehearsal — one patch per player, a song that appears while playing

> **Status: PROPOSED, first part CODED** (2027-01-02) — what runs today is in §12; the rest was agreed on a mockup.
> Points still open are in §11.

Related: [modes.md](modes.md) (modes), [band-scenes.md](band-scenes.md) (lane states, preset scenes),
[patches.md](patches.md), [arrangement.md](arrangement.md) (sections), [live-pages.md](live-pages.md) (the Rehearsal
page today), [pedalboards.md](pedalboards.md), [devices-people.md](devices-people.md) (who holds which lane),
[songs.md](songs.md) (repertoire and sync).

Mockup: [`mockups/rehearsal.html`](../mockups/rehearsal.html) — clickable, four steps, factory patches.

## 1. The idea

A rehearsal is a space to explore. Each player wanders through the sounds of their own patch; a structure emerges;
it becomes a song. **The preset is the result of a rehearsal, not its starting point.** On stage it is the reverse:
the preset is fixed and sets everyone's sound.

## 2. Words

| Word | Meaning |
|---|---|
| **Player** | a person, an instrument and an input of the card |
| **Patch** | one player's sound, with its scenes and stomps. One player = one patch at a time |
| **Preset** | the whole band's sound: one patch per player, and scenes that set all of them at once |
| **Patch controller** | acts on **one** player's patch: their phone, their pedalboard |
| **Preset controller** | acts on the **whole** preset: the tablet, the pedalboard in Gig |
| **Follower** | a player whose scenes are driven by another player's (§5) |

A pedalboard is a patch controller **or** a preset controller, never both at once.

## 3. Open modes and closed modes

| | Open: Pedalboard, Home, Jam, Rehearsal | Closed: Gig, Show |
|---|---|---|
| Needs a preset | no | **yes** |
| Who sets the scenes | each player, for themselves | the preset |
| A section change | is shown, and touches nobody's sound | sets everyone's scene |
| Structure | editable | fixed |
| Changing patch | yes | no |
| Own stomps | yes | yes |

- **A preset loaded in an open mode plays as it does today**: one player alone at home with a pedalboard notices no
  difference, and the pedalboard stays a preset controller. A player who takes their own sound detaches **their**
  lane only; the others stay on the preset.
- **Who sets the sound is a field of the mode**, `sound`: `player` (open) or `preset` (closed). The rest of the table
  follows from it, except two switches: own stomps from a phone when the preset decides, and editing the structure of
  a rehearsal when the players do ([modes.md](modes.md) §4.7; the page is Settings ▸ Mode).
- Entering Gig or Show without a preset is refused, and the message says what to do: make the song first (§7).

## 4. One player, one patch

1. **No overflow.** A gesture on one player's controller never changes another player's patch, scene, stomps or
   level. The only exception is a follower, and it is set explicitly (§5).
2. **Same switch numbers are not a conflict.** Nearly every patch has a stomp on #6: each #6 belongs to its own patch.
3. **Same layout everywhere**: #6–#10 above (stomps), #1–#5 below (scenes), on the tablet, on the phone and on the
   floor, with the patch's colours.
4. Calling a scene restores the stomps written in that scene, as today.
5. **Choosing a patch** uses the Designer's browser: sound setlists on the left, search, pages. The search also finds
   scene names. A tap loads the patch and the window stays open; ◀ ▶ go to the next patch without opening it.
6. **A player without a phone is never stuck**: the tablet opens the same controls for them.
7. A phone can lie next to the pedalboard and show the name of each switch and what is on.
8. Several MIDI pedalboards can be plugged in. Each is bound to a player, or to the whole preset.

## 5. Controlled by

Each player has a setting **Controlled by**: themselves (default), or another player. It is for a player who has no
controller, such as a bassist who wants the guitarist to change their sound.

1. **Scenes follow, stomps do not.** The leader's #6 never acts on the follower.
2. **Same number by default.** When the leader goes to #2, the follower goes to #2.
3. **Each line can be corrected**: "when the leader goes to #3, play #1", or "no change".
4. If the follower's patch has no scene with that number, their sound does not change.
5. **The last gesture wins.** A follower can still change sound from a phone or the tablet, and follows again at the
   leader's next scene change.
6. **No chains.** One can only follow a player who follows nobody. The screen says why a choice is missing.
7. Several players can follow the same leader. The leader's phone says who follows.
8. Changing the leader's or the follower's patch resets the corrections: they would point at other scenes.
9. In Gig and Show the setting has no effect: the preset already sets everyone.

## 6. The structure

1. **Nothing is needed to start.** The first section added creates a temporary song, "Untitled" with the date, saved
   continuously on the golem. It goes to golem.fm only if the band keeps it.
2. **Edited in place**, with no Edit button: name, number of bars, move, copy, remove, add after the selected section.
   Every gesture can be undone.
3. An edit made while the song plays never interrupts the section being played.
4. **Dated copies, no versions to manage.** golem keeps an automatic copy of a song's structure for each rehearsal in
   which it changed.
5. **During a rehearsal the golem has the last word.** golem.fm shows the current structure. A page opened before the
   change says so instead of overwriting it.
6. **Each take keeps the structure of its day.**

## 7. Make it a song

A table, one row per patch and one column per section.

1. **Each cell is a scene of that patch and its stomps**, or silence. A tap opens that patch's pedalboard for that
   section. Shortcuts: same as the previous section, use in every section, silent in this part.
2. **golem fills it in.** It knows every player's patch, scene and stomps at any moment:
   - *the structure ran while the band played* (REC on): each cell takes what was heard in that section;
   - *the band played freely with REC on*: the sounds and their times are known; the band places the sections
     afterwards, then the table fills;
   - *nothing recorded*: the scenes set at that moment fill every column.
3. **When a player changed sound inside a section**, the one played longest is kept and the cell is marked to be
   checked.
4. **The last row is the future preset.** Each of its scenes puts together one scene per patch, with its stomps. Two
   sections with the same combination share one scene.
5. **A preset has 8 scenes at most** (`MAX_SCENES`). Beyond that, creating is refused and the screen says to make two
   sections alike.
6. **Creating the song copies the patches into it** ([patches.md](patches.md) §4): a player who changes their patch
   later does not change the song.
7. A song that already existed offers two choices: **update it**, or **leave it as it was**.
8. Discarding asks for confirmation. Recorded takes are kept.

## 8. What changes in the existing contracts

| Today | With this contract |
|---|---|
| [band-scenes.md](band-scenes.md) §1.1, "one scene axis": a scene applies to everyone | true for a **preset controller**. In open modes each lane can hold its own current state |
| [band-scenes.md](band-scenes.md) §1.5, the pedalboard switches the whole band; one pedalboard per musician is out of scope | one pedalboard per player is **in** scope (§4.8) |
| `bridge/lane_stomps.py`: a phone toggles its own lane's blocks, and no scene | it also chooses the scene and the patch of its own lane, in open modes |
| `bridge/foot.py`: one pedalboard, one reader | several readers, each bound to a player or to the preset |
| [live-pages.md](live-pages.md) §3: the Rehearsal page plays sections | it also edits them and shows who plays what |

The data model already fits: a lane carries its `states`, and a preset scene picks one per lane with its level and
mute. §7 produces exactly that. What is missing is the **current state of each lane**, held by the bridge outside any
preset.

## 9. Replacing one patch without cutting the others

Changing scene inside a patch loads nothing and makes no gap. Changing **patch** rebuilds the whole rig today: the
whole band is silent for about 0.3 s. A lane must become replaceable on its own.

Measured on 2027-01-01, 96 samples at 48 kHz:

| | What the other players lose |
|---|---|
| Whole rig rebuilt (today) | everything, about 0.3 s |
| One lane replaced, unmodified engine, on the rack's real card | 8 to 21 skipped cycles of 2 ms per change |
| One lane replaced, **prototype engine**, on the rack's real card | 4 skipped cycles in 15 changes; nothing lost in most of them, 10 ms at worst |

- The prototype builds the new lane aside, lets it run silently, then plugs it in. Two plugin faults found on the way
  are fixed: the **cab plugin** (x42 zeroconvo) could destroy the impulse response it had just loaded, and bypassed
  **golem-fx** pedals kept computing (fixed in 0.8.7).
- Not tried yet: during a take, with MIDI lanes, the looper or the output stage.
- **Until the engine is ready**, a patch change cuts everyone for a moment, and the screen says it is best done between two songs.
  The rest of this contract does not depend on it.
- golem does not reserve a core per player: the engine spreads the lanes over the cores. Lanes are what must be
  independent.
- On REAPER, replacing a single lane has not been studied.

## 10. Build order

1. **Independent lanes**: the current state of each lane in the bridge; scene, stomps and patch of one's own lane from
   the phone and the tablet.
2. **Controlled by.**
3. **The structure**: editing in the Rehearsal page, temporary song, undo, dated copies.
4. **Make it a song**: what each lane played, with its times; the table; the preset.
5. **Several pedalboards.**

The engine work of §9 runs alongside and blocks none of them. Lot 1 can be tried in a rehearsal with phones only,
before buying any pedalboard.

## 11. Open points

1. **Gig, own stomps.** The mockup lets each player keep their stomps in Gig. To confirm in rehearsal.
2. **Changing a follower's sound without changing one's own** goes through the tablet. A switch that lends the
   pedalboard to another player was set aside: it is easy to forget whom one is controlling.
3. **Left out on purpose, to be reconsidered after real rehearsals**: a "Keep" button that stores a sound for a
   section while playing, and building the structure by tapping.
4. **golem.fm** must agree on §6.4 to §6.6 (dated copies, who wins, the structure of a take) before lot 3.

## 12. What is coded (2027-01-02)

| Piece | Where |
|---|---|
| The session: each player's patch, scene, stomps; the sections; undo | `presets/.rehearsal.json`, `bridge/rehearsal.py` |
| One function assembles the patches into a preset, live and for the song | `rehearsal.compose` |
| Routes | `bridge/routes_rehearsal.py` (`/api/rehearsal…`) |
| The golem's screen | `app/rehearsal.js`: `#/rehearsal`, and `/live` in a mode whose live screen is Rehearsal when no structured song is loaded |
| The phone | `Mine` in the Companion while a rehearsal is open (`app/mobile.js` `MySound`) |

How it holds together:

- The live assembly is a volatile preset with a reserved id, `rehearsal-live`, served by `store.load_preset` like the
  karaoke. **Its scenes are those of the player who holds the pedalboard**, surrounded by the current state of the
  others. So the pedalboard, its LEDs and `/live` need no special case, and a press on the floor reaches one player.
- Block and branch ids carry their player (`bass-1.comp-1`); scene keys written per block *type* are resolved block by
  block. Only the pedalboard's player keeps switches. Nothing can reach another player's chain.
- `tests/test_rehearsal.py` checks that every factory guitar, bass, voice and keys patch is compiled in the assembly
  exactly as it is alone, scene by scene.
- A phone acts on its own player: the person set on the input, else the only player of its instrument. With two
  guitarists, set the person on each input. The golem's screen, a tablet and a conductor act on everyone.
- A new section takes what everyone plays at that moment. Make it a song creates a preset **and** a song.

Not coded yet: Controlled by (§5), playing the structure and REC during the exploration, filling the table from a take
(§7.2), dated copies (§6.4), updating an existing song (§7.7), detaching one lane from a loaded preset (§3), several
pedalboards (§4.8). Loading another patch still rebuilds the whole rig (§9). Only the pedalboard player's looper,
backing and expression pedals are mounted.
