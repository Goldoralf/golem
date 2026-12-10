# Updating a golem, and cutting a release

> **Status: CODED (2026-11-06)** — the "Update to …" button of Settings ▸ About. The git way is checked end to end on
> throw-away installs (a git clone and an extracted archive, v0.6.0 → a test v0.6.1) and on the maintainer's rack; the
> archive way (§3) on a Windows/macOS-style copy against the real GitHub (v0.6.0 → v0.6.1), **not yet on a real
> Windows or Mac**.

## 1. What the button does

`GET /api/system/update?fetch=1` (`bridge/routes_system.py`) runs `git fetch --tags origin` and compares `HEAD` with the
highest **tag** (`git tag --sort=-v:refname`): `up-to-date`, `update-available`, `ahead` (a dev rack in front of the
release) or `no-release`. Only tags count — `main` is never offered. `notes` is the **message of the annotated tag**,
signature stripped: the screen shows it as "What's new in …". Commit subjects are written in French (CLAUDE.md, rule 4)
and are never shown.

`POST /api/system/update {tag}` refuses local code changes (machine state under `config/`, `presets/`, `sets/`,
`mappings/`, `setlists/` does not count), checks the tag signature when a release key is declared
([`release-signing.md`](release-signing.md)), sets aside tracked local state (`bridge/local_state.py`), runs
`git checkout <tag>`, then restarts:

- **Linux**: `provision/reload.sh` — the bridge, and **REAPER too when its scripts changed**: `start.sh` records the git
  tree of `reaper/` in `presets/.reaper-tree` when it launches REAPER; `reload.sh` relaunches REAPER when the current
  commit's `reaper/` differs, or when nothing was recorded (a REAPER launched by an older version — the case of an
  update started by v0.6.0, which does not know this). `reload.sh --with-reaper` forces it. An uncommitted Lua edit
  does not count (same commit): reload it by hand (CLAUDE.md, rule 1). The rig comes back on its own: the bridge's
  startup policy recalls what was playing.
- **Windows, macOS**: `provision.desktop restart` — window, REAPER and bridge.

## 2. An install that came from an archive

On a machine without git (a fresh Ubuntu), `provision/bootstrap.sh` downloads the release **archive** instead of
cloning — and a folder without `.git` could never update. git arrives with the system packages
(`provision/packages.txt`), so right after them the installer links the folder to the repository
(`installer/platform_linux.ensure_git_repo`): `git init`, `origin` = the public repository, fetch of the installed tag
only (depth 1), `git reset` (the index follows the release, the files are not touched), then any file the archive
left out. The release name comes from the folder name: the bootstrap's cache (`golem-<tag>`), or the "Source code" zip
of a GitHub release, which unpacks into `golem-0.6.1` — without the `v` of the tag, put back. Never fatal: if it fails,
the install goes on and the button falls back to the archive way (§3). It is git the tool that is needed, never a
GitHub account: the repository is public.

## 3. Updating without git — Windows, macOS (by archive)

Windows and macOS installs are copies without `.git` (the PowerShell bootstrap always downloads the archive, and
neither installer installs git — Git for Windows is a heavy, elevated dependency, and the first `git` on a Mac opens
the Command Line Tools dialog). There the button redoes what the installer does (`bridge/release_update.py`), chosen
by `routes_system` whenever the install is not a git repository:

1. **Check** (`GET /api/system/update?fetch=1`, only on "Check for releases"): GitHub's `releases/latest` — the
   bootstrap's own request — gives the tag and its notes; the answer is kept in `presets/.release-check.json` for
   About's dot. The installed version is `.golem-release`, written by the installer (`installer/desktop_steps`, from the
   folder name) and by every update; an install without it is "unknown" and is offered the latest release. Response
   `mode: "archive"`.
2. **Update** (`POST`): the tag's zip (`/archive/refs/tags/<tag>.zip`, as `bootstrap.ps1`), extracted into a temporary
   folder (no member may leave it), copied over the install by the installer's own `desktop_steps.step_source` —
   `presets`, `sets`, `mappings`, `config`, `setlists`, `recordings`, `assets` are never overwritten —, then the files
   the previous version had and this one has not are removed (manifest `.golem-files`; never local state), and the
   version is written.
3. **Python packages**: if `bridge/requirements.lock` changed, pip runs — on Windows and macOS **after** the bridge has
   stopped (a loaded module cannot be replaced on Windows): flag `.golem-pip-pending`, read by
   `provision/desktop.py restart`; on Linux at once.
4. **Restart**: the same as the git way — everything on Windows/macOS, `reload.sh --with-reaper` on Linux (without git,
   the scripts' fingerprint cannot be compared).

When a release key is declared (from v0.6.2), the release's signed file list is checked before anything is copied
([`release-signing.md`](release-signing.md) §5).

## 3 bis. What an update does not carry: golem's own effects (golem-fx)

The update brings the code of a release, not its plugins. golem-fx is placed by the install (`install-golem-fx.sh`
on Linux, the setup on Windows and macOS). A golem installed before golem-fx existed (v0.6.4 and earlier) would keep
its previous plugins under a factory rebuilt on golem-fx, and the blocks only golem-fx plays would stay out of the
sound. So the restart that follows an update catches up (2026-11-22):

- **When** (`provision/golem_fx.py --needed`): no `GoleM FX ….vst3` bundle on the machine, **or** (2026-11-26) the
  release placed is not the one this code pins (`VERSION`, read from `~/.local/share/golem/golem-fx-release.json`,
  written by every placement). A placement from before that file counts as older and is placed again once, so an
  updated golem moves to the pinned release (`provision/golem_fx.py` `VERSION`) by itself. Dev builds (`tools/golem-fx-install.py`) are never replaced: when
  every bundle present is one, nothing is done.
- **Linux**: `reload.sh` (the restart after an update, git or archive) and `start.sh` call
  `provision/lib-golem-fx.sh` before REAPER starts; `reload.sh` also restarts REAPER when plugins were just placed,
  since REAPER only sees a new plugin at its start. Nothing without network (a 5 s probe: a golem offline on stage
  never waits for a download); a failure is retried at the next start.
- **Windows, macOS**: `provision.desktop restart` (the restart after an update) places the pinned release before it
  starts REAPER and the bridge again (`_pending_golem_fx`, 30 s per network read).
- Never fatal: without golem-fx the blocks keep their previous plugins. `GOLEM_FX_CATCH_UP=0` turns it off.

The **Golem Engine** is caught up the same way since 2026-11-27 (it was not before: a golem installed with 9.9-g3
kept it under code that pins 9.9-g8):

- **When** (`provision/golem_engine.py --needed`): the installed package (`~/opt/golem-engine`) is not at the version
  this code pins (Linux `VERSION`; Windows and macOS `pins.json` `golem_engine.version`). Never for a dev tree
  (`~/golem-engine`) or `GOLEM_ENGINE_DIR`, and never when no engine is installed: adding one would change what a rack
  that stayed on REAPER can pick, so the install line does that.
- **Linux**: `start.sh` (so also `reload.sh`, the restart after an update) calls `golem_engine_catch_up`
  (`provision/lib-engine.sh`) before it starts the engine. The download and the atomic placement run while the old
  engine still plays (the old one is kept as `golem-engine.prev`); only then is the running engine stopped and the new
  one started. No network (5 s probe): nothing, retried at the next start.
- **Windows, macOS**: `provision.desktop restart` (`_pending_golem_engine`), while golem is stopped.
- Never fatal: a failure keeps the previous engine. `GOLEM_ENGINE_CATCH_UP=0` turns it off.
- Not done: no automatic return to `.prev` if the new engine does not start (`golem_engine.rollback` exists, nothing
  calls it on this path yet).

The **NAM VST3 built by golem** (Windows) is caught up since 2026-12-10 (CODED; checked on the maintainer's Windows box,
which was already at the pin: the elevated step ran and changed nothing). Before, only the graphical installer ran the elevated
`install-system.ps1 -Nam`, so an updated rack kept its 0.7.15 build under code that pins 0.8.1:

- **When** (`provision/nam_vst3.py` `needed`): the witness `golem-nam-version.txt` differs from `pins.json`
  `nam_golem.version` **and** the DLL is one the elevated step replaces (the official 0.7.13 or an earlier golem build,
  by sha256). A NAM someone installed themselves is never touched, nor asked about.
- **Where**: `provision.desktop restart` (`_pending_nam`, after an update from Settings ▸ About) and `setup` (the update
  path of a clone), while REAPER and the engine are stopped. **One Windows prompt (UAC)**, on the PC's screen.
- Not under `golem server` (nobody is in front of the PC to approve): the next setup, or an update from the window,
  offers it.
- Never fatal: a refused prompt keeps the previous NAM and asks again at the next update. `GOLEM_NAM_CATCH_UP=0` turns
  it off. macOS has the same gap (`install-system.sh`), not covered: nobody runs golem on a Mac yet.

## 4. Which REAPER is the rack's

`provision/lib-reaper.sh` (`rack_reaper_pids`) and `routes_system._rack_reaper_pids`: a process named `reaper` that is
**not a zombie** and **not a bench** — `tools/check-rig-materialize.py` and `tools/shell_snapshot.py` start theirs with
`-cfgfile`. A bare `pgrep -x reaper` saw a bench's zombie: `start.sh` believed REAPER was open and the restart stopped
it without relaunching it; `pkill -x reaper` also killed the bench's REAPER. The output of the relaunch goes to
`/tmp/golem-reaper-restart.log`.

## 5. Cutting a release

Run **`tools/release.py vX.Y.Z`** first ([release-checklist.md](release-checklist.md)): it walks the pins, what an update
brings, the whole suite, the rig, the notes, and ends by asking for `release.sh` in the maintainer's terminal;
`release.sh` refuses to sign until its record is complete (`GOLEM_RELEASE_NO_RECORD=1` overrides it, said in the notes).

1. Everything on `main`, CI green on that commit, `tools/public_export.py --summary` at 0 forbidden occurrences.
2. `tools/release.sh vX.Y.Z notes.md`: an **annotated, signed** tag, version bumped (`v0.6.1` → `v0.6.2` for fixes) —
   never move a published tag. Its message is the release notes, **in English** — the update screen shows it. The
   script refuses an unclean tree, a HEAD that is not `origin/main`, a red CI or a non-zero public scan.
3. The script then publishes the GitHub release, marked **Latest** (not pre-release: the bootstrap and the update read
   "latest"), with the same notes and the signed file list (`SHA256SUMS`, `SHA256SUMS.sig`); GitHub attaches the
   source archives itself.
4. The website's Download button points at `releases/latest`: nothing to change there.

## 6. Not covered yet

- The golem-fx catch-up (§3 bis) is proven by tests on its parts (the check, the shell library with a fake network,
  the order in the launchers), **not by a real update from v0.6.4** on a machine, on any system.

- On a git install (Linux), Python dependencies are not reinstalled by the button: a release that changes
  `bridge/requirements.lock` needs that step there too (the archive way already has it). None did up to v0.6.1.
