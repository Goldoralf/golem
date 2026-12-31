# Gear registry — sound cards and USB devices

> **Status: CODED** — the sound-card registry (`config/cards/`), card adoption and declaration, the "active card unplugged" banner, and the known-devices registry (`config/devices.json`, "known ≠ connected") are built.

**Probe first, enrich afterwards, never depend on a database to work.** An unknown card must be
usable generically (IN 1..N, OUT 1..N) with only what the system can probe (ALSA/USB). A descriptor
only adds comfort: printed labels, headphone behaviour, safe buffer. The stable identity of any USB
gear is its **VID:PID**, never its ALSA enumeration order.

Per family:

| Family | Approach | Where |
|---|---|---|
| Sound cards | registry filled by the probe, optional enrichment | `config/cards/` (this page) |
| USB MIDI devices (keyboards, pads, drum modules) | known-devices registry + calibration profiles | `config/devices.json` (this page), [calibration.md](calibration.md) |
| Foot controllers | curated integrations (a new model is work, not a file) + learned devices | [pedalboards.md](pedalboards.md) |
| Controlled MIDI pedals | data-driven descriptors | [pedal-registry.md](pedal-registry.md) |

The per-card role assignment ("port → instrument") is the input map, not the registry: the registry
describes the **hardware**, the input map describes **your use** ([input-map.md](input-map.md)).

## 1. Sound-card registry — `config/cards/<id>.json`

Local state (git-ignored). Module `bridge/cards.py`.

```json
{
  "id": "V276",                    // ALSA id — key of the registry and of the input maps
  "usb": "2b5a:0023",              // VID:PID from /proc/asound/cardN/usbid
  "name": "Universal Audio Volt 276",
  "inputs": 2, "outputs": 2,       // probed (stream0)
  "midi": {"in": true, "out": true},
  "phones": "mirror",              // optional enrichment: mirror | pair:<n-m> | none
  "labels": {"in1": "MIC/LINE 1"}, // optional enrichment
  "buffer_safe": 192,              // optional enrichment
  "seen": "2026-10-05", "probed": true,
  "declared": false, "ignored": false,
  "alias": "XR18", "merged_from": "XR18"   // after a declared card was merged (§3)
}
```

- `cards.probe(cid)`: the descriptor of a **connected** card (Linux: `/proc/asound`, channels from
  `stream0`, MIDI presence; ALSA does not expose MIDI direction, so `in`/`out` are both the presence;
  Windows/macOS: the driver's opened channels).
- `cards.remember(cid)`: probe + write. Enriched fields (`phones`, `labels`, `buffer_safe`) of an
  existing descriptor are **kept**; the probe only refreshes what it can measure.
- `cards.known(cid)`, `cards.registry()`, `cards.usb_of(device)`, `cards.same_card(a, b)` (two names of
  one card, by USB identity across OS keys — [returns.md](returns.md) §2). `config/cards/` is local state: a
  Windows or macOS machine has no descriptor for a card a mode declared under its Linux name. `usb_of("hw:<id>")`
  then falls back to `cards.KNOWN_ALSA_USB`, the ALSA ids measured on real hardware (`v276` → `2b5a:0023`), the
  Linux counterpart of `provision/desktop.KNOWN_USB_ASIO`. Without it the mode "Home" (`hw:V276`) was not the Volt
  plugged in over ASIO, and the Designer laid lanes on the Linux wiring (fixed 2026-11-24).
- ALSA gives the **number** of channels, never their **independence** (a headphone jack usually
  mirrors OUT 1–2). That is declared (`phones`), never guessed ([mixer.md](mixer.md) §5).

### The face of a mixer (CODED 2026-12-31)

`library/catalog/card-panels.json` describes the **real connectors** of a card, by USB id (`cards.panel`). The Soundcard
page draws them instead of the USB channels: an XR18 has 18 channels each way, but its outputs (AUX, MAIN, PHONES) are
mixed on the unit. A card without a face keeps the channel view.

On such a mixer a channel plays **its jack or the USB return, never both**. golem's `1-2` therefore comes back on a chosen
pair, `main_out` in the descriptor (kept by `remember`), 17-18 by default on the XR18. The bridge passes it to the Golem
Engine at launch (`GOLEM_ENGINE_MAIN_OUT`, its first channel); there it is an **alias** of outputs 1 and 2, every other
number keeps its channel. The engine reports `main_out` in its status: without it (REAPER, an engine up to g14) golem comes
back on 1-2 and the page says so. The channel's USB switch is set by hand in X AIR Edit.

The number of USB sockets drawn is told by the user (`usb_ports` in `config/io.json`, 4 by default, 8 at most).

### Routes (`bridge/routes_system.py`, admin)

| Route | Effect |
|---|---|
| `GET /api/cards` | `{active, connected[], registry[]}`; connected cards carry `known`, `ignored`, `active`, `candidate` (connected, not active, not ignored — drives the "switch" banner); registry cards carry `connected`, `active`, `prepared` (an input map exists) |
| `POST /api/cards/adopt {id}` | adopt a connected card (§2) |
| `POST /api/cards/declare {id, name, inputs, outputs}` | declare a card never plugged (§3) |
| `POST /api/cards/main-out {pair}` | the pair golem comes back on (a mixer); restarts the Golem Engine |
| `POST /api/cards/usb-count {count}` | how many USB sockets this golem shows, 1 to 8 |
| `POST /api/cards/ignore {id}` | never propose this card (e.g. a dock's audio); descriptor kept |

## 2. Adopting a card

Linux (`cards_adopt`): `remember` → refuse a device without audio (a MIDI controller) → validate
`reaper.ini` has `alsa_indev`/`alsa_outdev` (backup `reaper.ini.golem.bak` once) → write
`config/io.json` (`device: hw:<id>`, `outputs_count`, `midi_out` = the card's MIDI port so the
Whammy follows) → reset MIDI output caches and rebind the foot reader → restart the engine, writing
`alsa_indev`/`alsa_outdev` into `reaper.ini` **after** REAPER has exited (it rewrites the file on
quit). `audio_reset` is not enough to change device. MIDI masks are not touched here:
`provision/reaper-ini-setup.py` computes them before each engine start.

Under the **Golem Engine** on Linux (CODED 2026-11-29), `routes_system.adopt_alsa` restarts the engine itself instead of
REAPER (`provision/start.sh` leaves a running engine as it is), writing `reaper.ini` right away when REAPER is not
running, and refreshes `state.inputmap` to the new card's input map. The engine reads its card **at each launch**
(`engine/ardour.launch_target`): it used to be read once when the bridge was imported, so a restart reopened the old card.

Windows: the card is an ASIO driver; macOS: a Core Audio device — adoption goes through
`desktop_audio.start_apply()`. On Windows and macOS, `desktop_audio.adopt(driver)` wraps it (CODED 2026-11-29; macOS blind,
never run on a Mac — `_mac_adopt_request`: the device's output follows when it has one): the chosen MIDI DIN
ports follow the card **before** the settings are written (`desktop_midi.follow_card`: a chosen port that is gone moves
to the new card's own MIDI port, if it has exactly one per direction; a port still present never moves), and under the
**Golem Engine** the engine is restarted once `reaper.ini` is written (it reads `asio_driver_name` at start;
`start_apply` only knows REAPER).

**Which cards are plugged in, on Windows (CODED 2026-11-29).** Windows has no `/proc/asound`, and the USB-identity table
(`provision/desktop.KNOWN_USB_ASIO`) knew two cards. Golem now asks the **drivers**: an ASIO driver whose hardware is
absent refuses its init (measured: Volt unplugged, Quantum, Studio USB, Revelator refuse; the iTwo plugged answers,
~100 ms each). `bridge/asio_probe.py --present <driver>…` probes several in a separate process, one JSON line per
driver; `cards.asio_present` caches the answers 20 s; `cards.asio_candidates` never asks a **generic** driver (ASIO4ALL
would answer for any card) nor the driver an engine holds (most ASIO drivers are single-client).

The input map of the new card seeds itself on first access (`inputmap._load`); the replaced card's
map stays in `config/inputmaps/`, so switching back needs no reconfiguration.

## 3. Declared cards

A card can be declared before it exists (`cards.declare`: `declared: true`, `probed: false`) so a
mode can name its inputs and presets can be prepared at home. Refused if the id is already probed.

When a card is plugged for real under a different ALSA id, `remember` → `_merge_declared()` merges
it if **exactly one** declared, unprobed card has the **same input count**: the input-map file is
renamed (and its `card` rewritten), local modes pointing at `hw:<declared>` follow, the declared
descriptor is removed, the probed one keeps `alias` and `merged_from`. One card, never two.

## 4. Active card unplugged

The screen says it; **during play** the rack never switches by itself. A gig output silently moving to another card
is worse than a visible silence.

**Except at start, on Windows, Linux and macOS (decision 2026-11-29, CODED; Linux the same evening; macOS blind).** When the configured card has not been seen present since
the bridge started (a fresh install, a card swapped between two sessions) and **exactly one** other card is plugged in,
golem adopts it by itself and says so (`state.cards.switched` → a blue "Sound card changed" banner); several → one
"Use …" button each; none chosen at all (`asio_driver_name` empty) → the same. The previous card plugged in again is
offered back (`state.cards.back`). Once the configured card has played (`monitors._CARD_AUTO["seen_present"]`), nothing
switches until the next start. "Absent" is the engine's own verdict for the Golem Engine (`.watch.log`: `ARRÊT : …
carte introuvable pour « X »`, `monitors._engine_missing_card`) — probing the driver while the engine opens it could
make that start fail — and REAPER's telemetry plus a probe of the driver it did not open for REAPER. The boot screen
names the missing card instead of "OSC silent" (`app/boot-model.mjs`), Health turns the sound card red, and the MIDI
DIN ports that are gone are said (`desktop_midi.din_missing`).
On **Linux** the same rule lives in `monitors._linux_card_auto`: absence is read from `/proc/asound`, and it must be
seen on two scans in a row (~6 s), because a USB card enumerates in several steps. The loading screen, which replaces
the whole app and so hides the "Use …" banner, shows one "Use <card>" button per candidate on its Sound card row.
On **macOS** (CODED BLIND 2026-11-29, never run on a Mac) the rule lives in `monitors._mac_cards` /
`_mac_card_absent` / `_mac_card_extras`: the card is the configured Core Audio device (`coreaudioindevnew`); "absent"
means REAPER did not open it **and** it is missing from the Core Audio inventory (`cards.mac_interfaces`) on two scans
in a row — a device that is plugged in but not opened never triggers a switch. Candidates are the plugged USB,
Thunderbolt, FireWire or PCI interfaces with inputs (never the Mac's built-in microphone); `<default system devices>`
never switches. The MIDI DIN ports follow by **name**: CoreMIDI names an interface's ports after the device
(`desktop_midi.mac_card_ports_from`).

- `monitors._poll_cards()` (every ~3 s) publishes `state.cards` with `active_present` and
  `active_name`.
- The app shows a **global banner** on every page (`app/main.js`): the expected card "is not plugged
  in", and one button per **plugged** card (same gesture as "Switch to it": `POST /api/cards/adopt`,
  engine restart ~10 s).
- The `/live` chip says **NO CARD** instead of NO AUDIO.
- The audio watchdog does not spend its single `audio_reset` while the card is missing; it keeps it
  for the first tick the card is back.
- Out of reach: REAPER's own "error opening input device" dialog at startup; adopting from the banner
  restarts REAPER, which closes it.

## 5. Known ≠ connected — `config/devices.json`

> **A device that has been connected to the rack is KNOWN. It stops being known only by an explicit
> gesture ("Forget"). Connected or not is a STATE shown everywhere, never a condition of existence.**

"USB n" is not a physical socket: it is the **rank** of the device among detected USB MIDI devices
(other than the sound card). Binding by rank lost devices when unplugged and let a new device
overwrite another's binding. So the rack binds **devices**, and the rank is a consequence.

Local state (git-ignored). Module `bridge/devices.py`. One entry per device, key = **VID:PID** when
ALSA gives it, else `name:<slug>` (re-keyed by VID:PID as soon as it is seen again,
`mark_seen()`):

```json
"09e8:0045": {"name": "AKAI MPK Mini Mk II", "usb": "09e8:0045", "kind": "midi",
              "roles": ["keys", "pads"], "person": "<roster id>", "nth": 1,
              "first_seen": "…", "last_seen": "…"},
"13b2:009c": {"name": "Alesis Nitro", "roles": ["drums"], "kit": "alesis-nitro", …}
```

- **The port is derived**: `devices.bindings()` returns `{usbN: {enabled, device, kind, roles, person?,
  nth?, kit?, key}}` for each known device currently detected at rank N — the shape every reader uses
  (`inputmap`, `vital`, hotplug, `routes_system`, `drumkits.resolve`, `compile_rig`,
  `provision/reaper-ini-setup.py`).
- **A known device that reappears, at any rank, is active without a gesture.** Two known devices
  plugged = two ranks, two lanes. An unknown device taking a rank **erases nothing**: it is listed
  with `known: false`, and binding it is a gesture.
- **Unplugged**: no rank, still known (roles, person, number, kit), listed as "○ not connected · last
  seen …". Actions that need presence (Measure, Calibrate) are disabled with their reason, never
  hidden.
- **`forget(key)`** is the only exit; `enabled: false` on `POST /api/soundcard/usb` and role `none`
  in the lanes sheet lead there, both explicit.
- **A calibrated controller profile is a known device** (`controllers.save` registers it). REAPER
  provisioning reads **all** known devices, unplugged included, so a controller plugged after boot
  keeps its MIDI mask bit.
- **Detection is cheap**: `devices.detected()` reads `/proc/asound/cards` only, with a 2 s cache. A
  shared source of truth must not cost the price of a probe (`aconnect -l` + PCM probes took
  ~900 ms per call).
- **Migration** (idempotent, first load): `config/soundcard.json` → devices, plus every
  `config/controllers/*.json` → known (keys + pads); the old file becomes `soundcard.json.migrated`,
  never deleted.

### Routes

| Route | Effect |
|---|---|
| `GET /api/devices` | known ∪ detected, each with `known`, `connected`, `port`, `hw`, `roles`, `person`, `kit` (resolved), `calibrated`, `first_seen`, `last_seen` |
| `POST /api/devices/{key} {roles?, person?, kit?}` | edit a known device, plugged or not (admin) |
| `DELETE /api/devices/{key}` | forget (admin) |
| `POST /api/soundcard/usb` | bind the device detected at a rank, or forget it (unchanged shape) |

Screens: Calibration ▸ Controllers and ▸ Drums list known ∪ detected with their state
("● connected · USB n" / "○ not connected · last seen …") and **Forget**; Soundcard ▸ an empty USB
port names the absent known devices ("plug it in, it activates by itself").

Out of scope: controlled MIDI pedals (`mappings/`) have no connected state — nothing can detect a
pedal on a DIN output. The pedalboard has its own (`measured` / `declared`).
