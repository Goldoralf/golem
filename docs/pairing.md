# Connecting a device: one ticket, one sheet, one page

**Status: CODED 2027-01-01** (audit and decisions by the maintainer, same day).

## What was wrong

Two systems had grown side by side. A **six-digit code** (10 min) always gave full rights; a **QR** (15 min) never did. Each
screen showed one or the other, so the other device regularly asked for the form that was not on screen.

| Where | Before | Now |
|---|---|---|
| Devices ▸ Connect a device | three steps and a hidden code, no QR | the sheet |
| Devices ▸ a person's card, ＋ Guest | a QR and a link, no code | the sheet, "who" already chosen |
| Devices ▸ Pairing code (screens) | a code, no QR | the sheet |
| Companion ▸ Pair a device (owner only) | a QR, no code | the same ticket, on a phone's screen |
| Continue on a tablet | a QR that only opened golem, and a separate code | the same ticket |
| Installer ▸ Done | the same two things | the QR carries the code |
| `golem pair`, `golem server` | a code for `/app/pair.html` | the same code; the plain address is enough |
| Golems ▸ a new golem | asked for a code; its instructions led to a screen that could show a QR | every ticket has a code |
| On the new device | `unpaired.html`, then `pair.html` | `pair.html` only |

## The ticket

`auth.create_invite` makes the only ticket: **a QR (or its link) and a six-digit code for the same access**. 15 minutes, one
device. Ten wrong codes kill every waiting code; the QRs cannot be guessed and stay. Changing who it is for (`id` in
`POST /api/auth/devices`) keeps the QR and the code already on screen. The ticket for a shared device
(`POST /api/auth/pair-code`) is the same on every screen while it has five minutes left. Both ways in
(`POST /api/auth/claim`, `POST /api/auth/pair`) end in `auth._accept`; the device keeps the ticket's id, so the sheet says
"✓ Connected" by itself.

`app/connect-sheet.js` holds the sheet and `useTicket`, also used by the Companion. `app/pair.html` is the only arrival page:
`lib.js` sends there any device golem does not know (`?lost=1` when its key was refused); `#c=123456` types the code.

## Rights: a connected device can do everything

golem is a tool to play music. There is no admin star to give any more (`auth.full`). Three exceptions:

1. a **guest with an end date** plays, and does not change golem's settings or delete;
2. someone known only from a **band attached to a shared rack** ([shared-rack.md](shared-rack.md)): they play, the machine is
   not theirs;
3. a device whose star had been removed by hand before this change (`admin: false`) keeps that. Remove it and connect it again
   to lift it.

🎼 **conductor** stays, on phones only. It protects the show, not the machine: a pocket must not change the song. A shared phone,
the first device and the phone of a band's owner or admin have it; the others get it from Devices.

## Words

**Connect a device** (a phone, tablet, computer or golem to this golem). **Link this golem** (to golem.fm). "Pair" is no longer
said on screen; it stays in file names, routes and the `golem pair` command. On golem.fm the wording is golem.fm's.

Linking a golem to golem.fm is another gesture, with its own code (`ABC-234`, 20 min, made by golem.fm): its different shape is
useful, it cannot be confused with the ticket.
