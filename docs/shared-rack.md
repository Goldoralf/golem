# A shared rack — several bands on one golem

> **Status: CODED** (2026-12-08) — FIXED by the maintainer, then built the same day on golem.fm and on the rack (§8);
> not yet tried with a real second band. Reviewed the same day by
> both golem.fm sessions (their points are folded in: §2, §4, §5.7, §7); the maintainer decided every open question
> (§7). A golem in a rehearsal room is an **open-access device**: every band attached to it uses it fully.

Related: [identity.md](identity.md) (roster, spaces, devices), [golemfm-protocol.md](golemfm-protocol.md) (pairing
§1, jobs §3, uploads §4), [connect.md](connect.md) (the rack's owner, phones), [modes.md](modes.md) (`mode.band`),
[input-map.md](input-map.md) (per-card wiring), [devices-people.md](devices-people.md), [setlists.md](setlists.md).

## 1. The situation

A rack lives in a rehearsal room or in a flight case that travels between homes. Several bands use it: the owner's
band, and another band (for example the children of a band mate) whose members the owner **does not belong to** and
should not have to join.

What happens today if the second band pairs the rack with one of its accounts (checked in the code, 2026-12-08):

- the rack holds **one** device token per server (`config/integrations.json`); the new token **replaces** the old
  one, so the owner's band disappears from the rack (`roster.sync` reads only the token owner's spaces);
- a new pairing **re-sends everything once** to the new account (`tones_sync._dest_key`, the first sync to a
  destination pushes every pack, preset, bank and setlist): the owner's presets and setlists would land on the
  other band's account.

Until this document is built: **one account pairs a rack**. A second band is added by making the pairing account a
member of it — or not at all.

## 2. The proposal: a band attaches to the rack

1. **The rack keeps one identity**: its device token and its life-long serial `golem_N` ([connect.md](connect.md)).
   The account that paired it first is the rack's **owner** (the notion already exists for "Use as the rack screen").
2. **A band attaches** with the gesture of a pairing: the rack's **local screen** shows a code and a QR ("Add a band
   to this golem"); an **admin or owner of that band** approves it on golem.fm. The rack's owner does **not**
   approve and is **not notified** (decided 2026-12-08): a rehearsal-room golem is an open-access device. The owner
   can detach any band at any time (§5.1). The approval **adds** the band to the rack; it replaces nothing.
   An attached rack **takes no slot** of the band and a band may attach **any number** of racks (decided 2026-12-08):
   a golem in a rehearsal room must be fully usable by every band that rehearses there.
3. golem.fm serves the rack the spaces **attached to the rack** (`GET /api/ext/band` → `bands[]`), plus the owner's
   personal space. The rack keeps reading `bands[]` exactly as today (`roster.reconcile`); only the server's notion
   of "which spaces" changes. The owner is not a member of the other band and sees none of its golem.fm pages.
4. **Detaching**: by the band's admin or the rack's owner, on golem.fm, or by the owner on the rack (Settings ▸
   Connect). The next roster sync removes the band from `bands[]` (§6). A plain member who leaves band B detaches
   nothing.
5. **Band B finds the rack on golem.fm.** A band's pages find "their" golem through `band_golems.devices_for`: the
   golem the viewing member ticked, else the band's **adopted** golems (`DeviceToken.band_id` / `band_slot`). An
   attached rack counts as an **adopted golem outside the slots**; with several, the page lets the member choose (as
   Follow's golem picker does). Otherwise B's setlist sends would not reach it, B's "stage-ready" would not read its
   presets (`rack_preset_list`) and B would never see it online.
6. **Follow** (the Composer's "Follow golem"): a member of B may follow a rack attached to B. What they arm or load
   (a riff, a song) acts **for B** (`space` = B) and goes through the same job classes as §5.2. Today a page follows
   only the golems of its own account (`DeviceToken.user_id == user.id`).
7. **Choosing who plays now** stays local and unchanged: a mode declares its `band` ([modes.md](modes.md) §6), the
   Rec block can change it for the evening. One mode per band ("Rehearsal — band A", "Rehearsal — band B") is the
   intended setup.

## 3. What must follow the band on the rack

A shared rack is only comfortable if switching band switches what the band set up. Today:

| What | Today | Decided |
|---|---|---|
| Roster, people on phones | per space (`bands[].people`) | unchanged |
| Destination of takes | per space (`take.band`, frozen at record time) | unchanged |
| Songs | carry their `band`, all shown | shown for the current band (+ the owner's personal space for the owner) |
| Setlists, banks | no band, all shown | carry a `band`; shown for the current band |
| Presets, patches, captures | no band | stay **rack-wide** on the rack (a sound is the room's gear, any band may play it), and each carries the band that brought it (`band`, new) — that decides where it is published (§4) |
| Input wiring (which input is Guitar 1, who plays it) | **per card** (`config/inputmaps/<card>.json`) | per card **and per band**: a band's map overrides the card's default |
| Output trims, mixer | rack-wide | rack-wide (the room's PA does not change with the band) |
| Click, recorder settings | rack-wide | unchanged; per mode where the mode already carries them |
| Foot setlist | per mode (`foot_list`) | unchanged |

The per-band input map is the important one: two bands on the same card plug differently, and the person on an
input is a member of one band only.

## 4. What goes up to golem.fm — and to which band

The rack writes to golem.fm **as the rack**, with attribution as metadata ([identity.md](identity.md) §2). With
several bands, every upload must name **one** destination space, and golem.fm must refuse an upload to a space
that is not attached to the rack.

| Upload | Destination |
|---|---|
| Takes, cuts, DI (`take-upload`, `upload-di`, recordings) | the take's frozen `band` — already the case |
| Songs (`push_songs_now`, `golem-upload`) | the song's `band` |
| Setlists, banks (`push_setlist`) | the setlist's `band` (new field); a setlist without band = the owner's |
| Presets, patches, packs, captures (`tones_sync`, `push_patches`) | the band that brought it (`band`): a preset installed for band B's song, or made on the rack while band B is current, is **B's** and is published to B — otherwise B's songs would have no rig on this rack and never read as "stage-ready" (golem.fm review). Without `band` (everything made before this): the owner's |
| Heartbeat, catalogue, rig manifest | the rack (golem.fm shows it to the owner; to an attached band only what it needs: the rack is online, its name, what is installed for that band) |
| Diagnostic reports, Ask golem | the rack, owner's consent (unchanged) |
| Backups to the vault | the owner's vault, **without other bands' rosters, avatars and takes** (§5.6) |

## 5. Security review

The threat model: the rack is physically accessible to several groups of people (members of each band, their
friends, a band mate's household); golem.fm accounts of different bands must not reach each other's data **through**
the rack; the rack's token and local disk are the shared assets.

### 5.1 Attaching a band

| Risk | Mitigation |
|---|---|
| Anyone with physical access attaches **any** band (a friend's, a stranger's) to the owner's rack | The attach code is shown on the local screen and on a full device of the owner's side ([pairing.md](pairing.md)), never to a guest with an end date or a member of an attached band. The owner neither approves nor is notified (§2): the attached bands are listed in Settings ▸ Connect on the rack and on the rack's page on golem.fm, with the admin who approved, and the owner detaches in one gesture. Accepted risk: physical access to the room is the gate, as for the room's key |
| A **fake rack code**: someone shows a band admin a code from **their own** rack, and the admin attaches the band to the attacker's rack — which then receives the band's roster (names, avatars), songs and setlists | The approval page names the **rack** (name, `golem_N`, its owner's display name, last seen place if presence is on) and asks the admin to check it against the rack's screen, which shows the same serial. The code is short-lived (minutes) and single-use (`409` once claimed, as `pair/poll` today) |
| Code guessing | Codes as today's pairing codes: high entropy for the poll token, rate-limited approval, expiry |
| A band member (not admin) attaches the band | Only `owner`/`admin` of the band may approve (the roster already carries `rights`) |

### 5.2 The job channel — the biggest risk

Jobs are a **remote control** of the rack ([golemfm-protocol.md](golemfm-protocol.md) §3): among others
`preset-delete`, `patch-delete`, `take-tag` (retags takes), `take-upload`, `take-source-release` (deletes take
sources), `upload-di`, `di-record` (records seconds of a live input), `mode-set`, `inputmap-set`, `recorder-set`,
`factory-reset`, `fetch-backup`, `rig-status` (full machine facts). Today golem.fm only queues jobs for the token's
own account, so every job comes from the owner. With several bands, **a member of band B must never drive band A's
data through a job**.

- **golem.fm** queues a job with the **space it acts for** (`space`, already an envelope key) and checks that the
  person who triggered it has the right in that space.
- **The rack checks too** (defence in depth — a compromised or buggy server must not be enough). Classes:

  | Class | Jobs | Accepted when |
  |---|---|---|
  | band-scoped | `take-tag`, `take-upload`, `take-cut`, `take-recut`, `take-source-release`, `upload-di`, `take-di-clip`, `song-push`, `song-install`, `song-load`, `golem-upload`, `setlist-push` | `space` is attached **and** every take / song / setlist named belongs to that space. `take-tag` may only move a take **out of nothing** (`band: null`) into the job's space, or between spaces both held by the job's author — never pull band A's take into band B |
  | person-scoped | `di-record` | the person is in the job's space **and** the rack is not in another band's mode right now (no recording an input someone else is playing) |
  | rig-wide | `mode-set` (except the band's own mode), `inputmap-set` on the card default, `recorder-set`, `factory-reset`, `preset-delete`, `patch-delete`, `remove`, `push-library`, `fetch-backup`, `t3k-install`, `rig-status`, `diagnostic-report` | the job's author is the **rack's owner** (golem.fm says so in the envelope, `by_owner: true`) |
  | install / preview | `install`, `preset-install`, `patch-install`, `patch-try`, `patch-preview`, `generate-preview`, `kit-*`, `groove-*`, `sample-pack`, `anim-pack-*`, `set-appearance`, `reamp`, `block-status` | any attached band; installs add, they never replace another band's object (`preset-install` already replaces only a golem.fm-origin preset with the same id — it must also be **the same band's**) |

- A job without `space` on a shared rack is treated as the owner's (today's behaviour), and refused if it names a
  take, song or setlist of another band.

### 5.3 The rack's token

One token now opens the API for **every attached band**. Whoever copies `config/integrations.json` (physical access
to the disk, a backup restored elsewhere) can act as the rack: read the songs and setlists of every attached band,
upload takes into their spaces.

- golem.fm scopes the token to **the rack** and grants per attached space only what a rack needs (§4); it never
  gives the token a person's rights (the rack is not a person — already the rule).
- **Revocation per band** (detach) and **rotation** of the rack's token from golem.fm (the owner's "this rack was
  stolen / lent"), the rack re-pairing with the same serial ([connect.md](connect.md): same `rack_id` = same number).
- Backups never carry the token: settings are an allow-list (`backup.SETTINGS_FILES`) that excludes
  `integrations.json`, `auth-devices.json` and the serial files — checked 2026-12-08.

### 5.4 The local screen and the disk — no partition on the machine

**The rack's owner has the machine.** Every take of band B is a file on the owner's disk; whoever holds the rack can
copy it. This contract protects against the **remote control** (jobs, uploads, the token), **not** against physical
access, and must not pretend to. The attach page says so to band B's admin, in those words.

The rack has **no login** ([identity.md](identity.md) §1): whoever stands at the screen is admin, and the disk is not
encrypted. On a shared rack this means:

- band B can **listen to band A's takes** and open its setlists on the local screen. Filtering the screens by the
  current band (§3) is **comfort, not security**; this must be said plainly in the attach screen ("everything kept on
  this golem can be opened by anyone in front of it").
- The protection that is real: what **leaves** the rack (§4, §5.2) and what golem.fm shows each account.
- **"Upload and remove from this golem"** (decided 2026-12-08): on a shared rack, the band is **offered**, per take
  or per session, to upload its recording to golem.fm and then delete it from the rack. It is proposed to the band,
  never automatic: the take is deleted only once golem.fm confirms the upload (its sha256), so nothing is lost.
  Until then the take stays readable from the local screen, as above.

### 5.5 Phones and the conductor

Phone invitations and guest passes are per rack (`bridge/auth.py`). A phone of band B stays paired after band B
leaves the room.

- A phone's person belongs to one space; when the current band changes, phones of other bands get **read-only**
  (no conductor, no Rec, no scene) until their band is current again.
- Detaching a band **revokes its phones** (§6).

### 5.6 Personal data of another band — and minors

Attaching copies onto the owner's machine the roster of another band: names, roles, avatars — possibly **minors**.

- **The approval page says it**: "attaching sends your members' names, instruments and photos to this golem, owned
  by <owner>, who is not in your band". golem.fm sends an attached band's roster **reduced** to what the rack uses
  (`id`, `name`, `roles`; the avatar only if the band's admin allows it); the owner's own band keeps today's roster.
- **Avatars**: no setting exists today, and members' `photo_url` are public URLs. A new setting on the space,
  "show our photos on attached golems" (`rack_avatars`), **default off**, shown on the approval page. When on, the
  roster of an attached band carries an avatar path served by `GET /api/ext/people/{handle}/avatar`, behind the
  rack's token, which **checks the right on every request** (built by golem.fm instead of signed URLs, 2026-12-08):
  a detach, or the band turning photos off, cuts the image at once. The rack downloads it at sync, as today.
- The rack keeps only what it needs (`roster.PERSON_KEYS`, already minimal) and deletes it on detach (§6).
- **Backups and the vault**: the roster cache (`config/.band.json`) and avatars are already outside the settings
  allow-list (checked 2026-12-08). Takes are not: the `recordings` category carries every take on disk. On a shared
  rack, a backup sent to the owner's vault must leave out the takes of other bands, and the per-band input maps (§3)
  must carry no person of another band.
- Diagnostic reports already carry no names (`diag.WHITELIST`); unchanged.
- **Parental consent is not handled** (maintainer, 2026-12-08): neither golem.fm nor the rack models it, and
  attaching does not wait for it. Who is a band's admin stays golem.fm's rule; the rack only enforces "admin
  approves". The reduced roster above is the protection that applies to every band.

### 5.7 Invariants (golem.fm review, 2026-12-08)

Each one is a test on golem.fm's side, and where it applies, on the rack's:

1. **One authorization function** for **every route that accepts the device token, HTTP and WebSocket**: "the
   token's owner belongs to the space **or** the space is attached to the token". The surface is wider than
   `/api/ext/…`: golem.fm counts 22 route files that accept the rack's token (module, tones, anim, inventory, vault,
   diagnostics, recordings, setlists, reamps, bands, card setups, connect, plugin recipes, TONE3000 relay, assistant,
   signing, separation, library, playlists…) plus the Follow WebSocket. The test walks the routes **read from the
   FastAPI app** that depend on `get_device_identity` or `get_device_identity_ws` — never a list of prefixes.
2. **Attaching gives no web right**: the rack's owner gets no access (read included) to band B on golem.fm, and band
   B gets none to the owner's personal space or band.
3. **`default` is never an attached space**: the rack reads `default` at first pairing and falls back to it when its
   current space disappears ([identity.md](identity.md) §3); if it could be B, an untagged take would go to B.
4. **Band B's rights count, not the owner's**: features and plans gated per account or per space (the `bands` flag
   that shows spaces in `ext/band`, a band's subscription) are read on **B** for B's data. **Already violated
   today**: `band_recordings._authorize_emitter` reads the `bands` flag on `device.user_id`, the rack's owner, to
   decide whether a take may go up to a band; the single function (1) fixes it.
5. **Rotating the rack's token** keeps the **same token row**: jobs (`ToneJob`), rig state (`GolemRigState`) and
   Follow sessions point at that row's id. As built by golem.fm (2026-12-08): the owner calls
   `POST /api/devices/{id}/rotate`, the old token is refused at once (401), and the rack **re-pairs**; a re-pairing of
   the same machine (`rack_id`) on the same account lands on the existing row, so `device_id` and `golem_N` stay. On
   the rack, the "already pushed" state is keyed by that `device_id` (returned by `pair/poll`, kept in
   `integrations.json` under its server; `tones_sync._dest_key`), so a rotation triggers no full re-send. A rack
   paired before 2026-12-08 has no `device_id` until it re-pairs and keeps the token-hash key.
6. **What B reads of the rack**: rig state, preset documents and the known-presets list are aggregated **per
   account** on golem.fm today (`GolemRigState`, `GolemPresetDoc`). Read rule: band B sees of the rack's catalogue and
   rig manifest only what carries `band` = B, plus factory content — never the owner's private presets. This needs the
   presets' `band` (§3) to travel in the **heartbeat and the catalogue**, not only at upload.

## 6. Detaching a band

On the next roster sync after a detach, the rack:

1. removes the band from `bands[]` (already: the catalogue is replaced by the server's);
2. a mode whose `band` was that space keeps working with **no** space (takes untagged, `band: null`) and says so —
   never silently retagged to another band;
3. revokes the phones whose person was only in that band;
4. deletes the band's cached avatars and per-band input maps;
5. keeps its **takes not yet uploaded** and tells the owner ("3 takes of <band> are still on this golem — upload is
   no longer possible; keep or delete"); they are never uploaded to another space;
6. removes the band's cached **songs and setlists** (they are the band's, served by golem.fm; a re-attach brings them
   back). Its **presets and captures** stay (the room's gear, §3) but are no longer published anywhere;
7. refuses any job still queued for that space (`space` no longer attached → error ack), and golem.fm drops the
   band's queued jobs on detach.

## 7. Questions decided (2026-12-08)

1. ~~Does the rack's owner approve every attachment?~~ **No** (maintainer, 2026-12-08): the band's admin approves;
   the owner is not notified, and can detach (§2, §5.1).
2. Presets and captures: rack-wide on the rack, published to the band that brought them (§3, §4, after golem.fm's
   review).
3. ~~Takes of band A readable by band B, or released after upload?~~ **Offered to the band** (maintainer,
   2026-12-08): "upload and remove from this golem", proposed, never automatic (§5.4).
4. golem.fm (reviewed 2026-12-08: feasible). What exists: a device token has one `user_id`, a `band_id` (the
   `default` only), a `band_slot` (`rehearsal` | `stage`) and a **two-consent offer** (`offer_band_id`, `offer_slot`,
   `offer_by_id`: an admin offers, the owner confirms) — a precedent for §5.1, but for one space per token. `bands[]`,
   take authorization and setlists all read the token owner's memberships; jobs (`ToneJob`) are addressed by
   `user_id` + `device_id`, with no space and no author distinct from the account; a token can be revoked, not
   rotated. To build: an attachment table (token ↔ several spaces), the single authorization function (§5.7.1),
   `space` + `by_owner` columns on jobs with the author's right checked at queue time, token rotation.
5. ~~Slots~~ **No slot** (maintainer, 2026-12-08): an attached rack takes none of the band's slots, and a band may
   attach as many racks as it wants — a rehearsal-room golem is fully usable by every band there (§2).
6. ~~Minors~~ **Parental consent is not handled** (maintainer, 2026-12-08, §5.6).
7. ~~Notifying the owner~~ **No notification** (maintainer, 2026-12-08): a rehearsal-room golem is an open-access
   device; the attached bands are listed where the owner looks (§5.1).

## 8. Build order

1. golem.fm: the single authorization function and its test over every route that accepts the device token (§5.7.1),
   then the attachment table and its gestures, `bands[]`, `devices_for` and Follow (§2), the read rule (§5.7.6),
   jobs `space` + `by_owner`, upload checks, the avatar setting and its token-gated route (§5.6), token rotation on
   the same row (§5.7.5). **Coded on golem.fm 2026-12-08**, not yet committed. No migration on the maintainer's dev database without the maintainer's consent.
2. Rack: job classes (§5.2) checked locally (`bridge/rack_spaces.gate`, before every handler); uploads route by band
   (§4: preset envelope `band`, patch and setlist documents carry `band`); presets carry `band` in the rig state
   (§5.7.6); "already pushed" keyed by `device_id` (§5.7.5); detach cleanup (§6, `rack_spaces.on_detached`, run by
   `roster.sync`; a band that was playing falls back to **no** space, `fallback: "detached"`) — **CODED 2026-12-08**.
3. Rack: per-band input map (`config/inputmaps/<card>@<band>.json` for an **attached** band, first seeded from the
   room's map without its people; the owner's spaces keep the card's map; `inputmap-set` from golem.fm is accepted
   only for the band that is playing); setlists born while an attached band plays carry its `band`; Songs and
   Setlists show the playing band's (the owner and "no band" see everything that is not an attached band's; the
   setlist on the pedalboard always shows) — **CODED 2026-12-08**.
4. Rack: attach screen with the warning (§5.4: Settings ▸ Connect ▸ golem.fm ▸ "Bands on this golem", `app/connect-bands.js`,
   routes `/api/golemfm/attach…`, admin only); "Upload & remove from this golem" per take and per session in Library ▸
   Tracks ▸ Recordings, shown on a shared rack only (`uploader.upload_and_remove`: uploads mix, lanes, DI and MIDI,
   then deletes only when golem.fm has every file, `done`, same `sha256`; otherwise the take stays and the report
   lists what is missing); phones of a member of the other side only are read-only (`auth.other_band_ok`, writes
   refused except `/api/auth/…`, `rights.other_band` explains it on the Companion); backups leave out attached
   bands' takes (`rack_spaces.foreign_take_names`) — **CODED 2026-12-08**. Not yet tried with a real second band.
