# The other golems on the network

**Status: CODED 2027-01-01.** Mockup: `mockups/golems-around.html`.

Settings ▸ Connect ▸ **Golems** lists the golems of the local network and acts on them. The desktop entry "Connect to
another golem" shows the same list without starting the computer's own golem.

## What the screen does

| State | Meaning | What can be done |
|---|---|---|
| ON | connected, switched on | open it in this window; restart or shut it down if it is a dedicated golem; forget it |
| NEW | found, not connected (or it no longer knows this golem) | type the six-digit code under the QR of its Devices ▸ Connect a device, once ([pairing.md](pairing.md)) |
| OLD | it answers, but from before `GET /api/hello` | nothing from here: update it first |
| off | connected before, does not answer now | wait for it, or forget it. A golem that is off cannot be switched on from here |

- **Add by address** is for a golem that mDNS does not show (other subnet, filtered network).
- **Opening** replaces the page of this window. This golem keeps running. In place of the logo, the bar shows the name of
  the golem you are on; tapping it offers "‹ Back to" the one you came from.
  Closing the window over there stops golem desktop here, as its cross always does (`app.stop_if_window_closed`).

## How it works

- **Finding**: every golem already announces itself (`bridge/reach.py`, `_http._tcp`, name starting with "GoleM").
  `bridge/golems.py` listens from the first time the page opens, then asks each address `GET /api/hello`.
- **`GET /api/hello`** is open (`auth.PUBLIC_GET`): `golem`, `id`, `name` (the computer's name), `dedicated`. The id is a hash of
  `connect.rack_id()`, which is never sent itself. With a valid device token it adds `admin`, `preset`, `card`, `version`,
  `recording` and `power`.
- **Connecting**: this golem becomes an ordinary **device** of the other one (`POST /api/auth/pair` with its name): kind
  Computer, visible and revocable in the other golem's Devices. The token stays in `config/golems.json` (0600,
  gitignored, not in backups) and never comes out of the API.
- **Opening**: the other golem gives a one-time code (`POST /api/auth/handoff`, 60 s). The window exchanges it on the other
  golem's `/app/connect.html#h=…`, which also keeps the way back (`b`, `n`) for that tab only.
- **Forgetting** also removes the device on the other golem when it answers.
- **Without a bridge**: `provision/golems_window.py` serves the same page (`app/golems.html`) and the same module on `127.0.0.1`,
  on a free port, until the page stops asking.

## Rights

`/api/golems` is closed to limited devices, reads included: whoever opens a connected golem from here gets there the rights this golem
has, so a guest's phone must not.

Known limit, shared with every golem address on a local network: traffic is plain HTTP, and a machine of the same network that
copies a golem's id could receive this golem's token. Connect only on a network you trust.
