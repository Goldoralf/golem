# Updating golem and what it depends on — one checklist per entity

> **Status: FIXED** (2026-11-30, asked by the maintainer: "for each project and dependency, the checklist to update
> it"). One section per entity of the snapshot page (`tools/snapshot.py`, the same order as its view by level). Every
> section has the same five parts: **when**, **steps**, **tool**, **check**, **pitfalls met**. A procedure that lives in
> another repository is linked, not copied. When a step changes, change it here; the snapshot's panels link to these
> sections.

The order between entities: a dependency is published **before** golem pins it, and golem is released last. The
usual chain is: the component (Golem Engine, golem-fx, a plugin) → its release on golem-binaries → `tools/bump.py` in
golem → the checks → `tools/release.py`.

## golem

The rack itself: what is released.

- **When.** Whenever `main` carries changes the musicians should get; never with a red line on the snapshot.
- **Steps.** [release-checklist.md](release-checklist.md), items A1–D15, in order.
- **Tool.** `tools/release.py vX.Y.Z` walks every item (resumable: `--status`, `--done ID`, `--skip ID "why"`);
  `tools/release.sh` signs, run by the maintainer.
- **Check.** `after.verify`: the tag verifies against `provision/release-signers`, `releases/latest` is the new tag,
  the release carries `SHA256SUMS`, `golem-setup.exe` and their signatures, Settings ▸ About says up to date. The
  snapshot's *Windows setup* line is red while the latest release has no `golem-setup.exe`
  ([installer.md](installer.md) §1 bis); fix: `tools/build_setup_exe.py vX.Y.Z --upload --sign ~/.ssh/golem_release.pub`.
- **Pitfalls met.**
  - The GNOME keyring agent lists the release key but refuses to sign ("agent refused operation"): use a private
    agent for the release, `eval "$(ssh-agent -s)" && ssh-add ~/.ssh/golem_release && tools/release.py vX.Y.Z --yes
    publish.sign; ssh-agent -k`. Mind the `-k`: without it a second agent starts and the first keeps the key loaded.
    A failed signature leaves a local unsigned tag: `git tag -d vX.Y.Z`.
  - The public scan finds first names that other sessions wrote in comments: run it before tagging, not only at the
    end (v0.7.2, v0.7.5).
  - The whole suite, never only the tests of the subject (v0.7.2: a manifest change broke a macOS test).

## Golem Engine

golem's own audio engine, built from Ardour in [Goldoralf/golem-engine](https://github.com/Goldoralf/golem-engine),
published by golem-binaries for Linux and Windows. macOS: not ported (REAPER only).

- **When.** golem needs a change of the engine itself (C++ patch) or of its watcher (`golem/engine/*.lua`). A dev tree
  runs the watcher from its sources: a Lua-only change plays on the dev box without a release, but every installed
  golem needs one.
- **Steps.**
  1. Commit on golem-engine `main`, push.
  2. Tag `golem-engine-9.9-gN` on that commit, **lightweight** (an annotated tag breaks the build's `git describe`),
     push the tag. Never move a pushed tag: if the release fails, fix and take the next number (g9 was tagged and
     never released).
  3. golem-binaries ▸ Actions ▸ **golem-engine** ▸ Run workflow: `ref` = the tag, `changes` = one paragraph "What
     changed since 9.9-gM". Linux (container Ubuntu 22.04) and Windows (windows-2022, MSYS2 UCRT64) build in parallel,
     each package starts once on the dummy backend, then one release carries both (≈ 1 h, Windows is the long one).
  4. In golem: `tools/bump.py golem-engine 9.9-gN --system both`.
  5. The release bench on the **published** Linux package, the rack's engine stopped (port 3819 is shared):
     `tools/check-engine-ardour.py --engine-dir <extracted package>`, five runs (≈ 350 s each).
  6. A paragraph in [ardour-plan.md](ardour-plan.md) under the last release; then the golem release.
- **Tool.** golem-binaries `.github/workflows/golem-engine.yml`; `tools/bump.py`; `tools/check-engine-ardour.py`.
  By hand on Windows: golem-engine `golem/tools/win-lv2-deps.sh`, `win-build.sh`, `bundle.py`.
- **Check.** The snapshot's Golem Engine panel: published = pinned on both systems. An installed engine moves at the
  next start after a golem update ([update.md](update.md) §3 bis).
- **Pitfalls met** (all fixed, 2026-11-29). On a clean Windows runner: `rm -rf sfizz` deleted `sfizz.exe` (MSYS2
  resolves a missing name to its `.exe`); the LV2 script needed Python and a compiler that only `win-build.sh` installed;
  waf picked the runner's MSVC (`--check-c-compiler=gcc`); MSYS2's `sha256sum` writes `*./name`. The bench's take
  alignment check fails when a note was played before the take started: read its delays before calling it a fault.

## REAPER

The second audio engine (Cockos, commercial), pinned per system.

- **When.** A new REAPER that golem wants, or a fix golem needs; never a version nobody played.
- **Steps.** Install it on the rack (Settings ▸ About ▸ REAPER ▸ Update engine), **play the rig**, then
  `tools/bump.py reaper X.YZ --played-on-rig`; macOS is installed by hand from reaper.fm.
- **Tool.** `tools/bump.py reaper` (refuses without `--played-on-rig`); [update.md](update.md) for the in-app update.
- **Check.** The snapshot's REAPER panel; Settings ▸ About ▸ REAPER on each system.
- **Pitfalls met.** Old licence keys refused by REAPER 7.79 and later ("license couldn't be decoded"): a current key
  from Cockos fixes it. On Windows a REAPER that does not close by itself is closed by force after the update.

## golem-fx

golem's own effects (VST3, [Goldoralf/golem-fx](https://github.com/Goldoralf/golem-fx)), on the three systems.

- **When.** A new or changed pedal golem should play.
- **Steps.**
  1. In golem-fx: `cargo test --workspace --release` and the bench (`gfx-bench check <crate>`), then tag the version.
  2. golem-binaries builds it **by itself** (`golem-fx-watch.yml` polls the tags, then `golem-fx.yml`: Linux,
     Windows, macOS, presets, SHA256SUMS). If that build fails it is not retried: run the golem-fx workflow by hand.
  3. In golem: `tools/bump.py golem-fx X.Y.Z` (ten files), then `tools/sync-golem-fx-manifest.py` and
     `tools/sync-golem-fx-presets.py` from the tag.
  4. If pedals changed: new factory demos (see Factory content).
- **Tool.** golem-binaries `golem-fx.yml`, `golem-fx-watch.yml`; golem `tools/bump.py`, the two sync tools.
- **Check.** The snapshot's golem-fx panel (repository = published = pinned, parameter manifest at the tag);
  golem.fm's "golem-fx it draws" and golem-site's `/fx` page.
- **Not written yet.** golem-fx has no release checklist of its own (its README gives the build commands): the steps
  above are the whole procedure known today.

## golem-binaries

The publication depot ([Goldoralf/golem-binaries](https://github.com/Goldoralf/golem-binaries)): it hosts the Golem
Engine, golem-fx, the prebuilt Linux plugins and the factory demos. Nothing is "updated" there by hand: each family has
its workflow, and each workflow's header says how to run it.

| Family | Workflow | Started by |
|---|---|---|
| `golem-engine-*` | `golem-engine.yml` | by hand, with the engine tag |
| `golem-fx-*` | `golem-fx.yml` | `golem-fx-watch.yml`, for each new golem-fx tag |
| `linux-plugins-vN` | `linux-plugins.yml` (`build/linux/build.sh`) | by hand, with the release tag |
| `factory-demos-vN` | none: `tools/pack-factory-demos.py` on the rack | the maintainer |

- **Check.** The snapshot's golem-binaries panel: for each family, published = pinned.
- **Pitfall.** GitHub suspends a scheduled workflow after 60 days without a commit in the repository (the golem-fx
  watcher).

## Factory content

The factory patches' demos (`factory-demos-vN`), shared with golem.fm.

- **When.** The **catalogue** version moved since the demos were rendered: some blocks have no demo (red in the
  snapshot, blocks a release). When only golem-fx moved, every block has its demo, played with the version before
  (orange, does not block): render again if its changelog changes a sound.
- **Steps.** [release-checklist.md](release-checklist.md#factory-content): render on the rack
  (`tools/pack-factory-demos.py`, about an hour, nobody playing), publish, `tools/bump.py factory-demos
  factory-demos-vN`, then send the tag to golem.fm, which serves the same release.
- **Check.** The snapshot's Factory content panel: published = pinned by golem = served by golem.fm, rendered with the
  pinned golem-fx and catalogue.

## Empty shell

The demo golem (the app, a factory snapshot and examples, no audio engine) that golem.fm and golem-site serve.

- **When.** The app changed since the shell golem.fm serves, and the maintainer wants the demo to show it. Keeping
  the old one is a decision: `provision/pins-held.json` key `shell`, for one release.
- **Steps.** After the golem release: `tools/shell_release.py vX.Y.Z` (≈ 7 min), then hand
  `~/golem-doc-work/pin-<commit>/HANDOVER.md` to the golem-fm session. The chain beyond is golem.fm's and golem-site's.
- **Tool.** `tools/shell_release.py` (wraps `tools/shell_snapshot.py`); the `after.shell` step of `release.py`.
- **Check.** The snapshot's Empty shell panel: golem.fm runs = golem-site runs = the last extraction.
- **Reference.** [release-tool-plan.md](release-tool-plan.md) §3 bis.

## golem-site

golem.fm's public site (temporary, until golem.fm serves it), repository `~/code/golem-site`.

- **Steps.** Its own procedure, in its `CLAUDE.md` ("La procédure"): the skills `/update-site` then `/deploy-site`
  (`tools/update_site.py --commit <tag> --snapshot <dir>`, `tools/deploy_site.py --check`, then the publication).
  Docs only: `tools/update_site.py --site-only`.
- **When.** A golem release where the docs or the shell changed.
- **Pitfalls.** It publishes to a **public** repository (Goldoralf/golem.fm): the denylist scan must find nothing, and
  the maintainer gives the go-ahead before `deploy_site.py` pushes.
- **Check.** The snapshot's golem-site panel: its shell = golem.fm's, its docs built from golem.fm's last doc commit.

## Third-party plugins

What the installers pin from upstream (Dexed, NAM, Surge XT, sfizz, PaulXStretch…).

- **When.** An upstream release golem wants, after a few weeks (a release published the same day is held on purpose,
  with its reason in `provision/pins-held.json`).
- **Steps.** Read the changelog; `tools/bump.py dexed|surge X.Y.Z`; play the blocks that use it.
- **Not automated.**
  - **NAM LV2**: golem carries a crash patch (`provision/install-nam.sh` `NAM_COMMIT`, `provision/patches`). A new
    version means rebasing the patch, rebuilding the prebuilt archive in golem-binaries (`linux-plugins`), and rerunning
    the 50-recall crash bench.
  - **The prebuilt Linux plugins** (`linux-plugins-vN`): build them in golem-binaries, then edit
    `provision/fetch-prebuilt.sh` and `provision/downloads.sha256` by hand.
- **Check.** The snapshot's Third-party plugins panel: pinned / upstream latest, a delay kept on purpose shown orange
  with its reason.

## golem.fm

The service, its own product with its own cycle: repository `~/code/maestrium` (renamed golem-fm on GitHub only: the
folder, the code, the compose files and production keep the name maestrium). The golem-fm session owns these
procedures; this section summarises them (as it described them on 2026-11-30) and points to its files.

- **Where it is written.** `deploy/RELEASE.md` (the whole procedure, §0–§7, with the table of copies),
  `backend/tools/release.py` (status / `sync [--apply]` / `check` / `--head`), `deploy/update.sh` (deployment, usage in
  its header), `deploy/sync-demo-media.sh` (the sounds), `deploy/README.md` (the Docker install).
- **A release.** A git tag `vX.Y.Z` only (no GitHub Release, no changelog), with the maintainer's go-ahead. Before it, in
  order: `python3 backend/tools/release.py` (exit 0 = every copy is current), `release.py sync --apply`,
  `release.py check`, `cd backend && uv run pytest`, `cd frontend && npm run typecheck && npx vitest run && npm run build`.
- **Deployment.** `deploy/sync-demo-media.sh` when sounds changed; on the server `./deploy/update.sh --ref vX.Y.Z`
  (the same script rolls back with an older tag); then open /library/patches, /library/tones, /the-golem and the docs.
- **What golem asks of it.**
  - A golem release: `release.py` compares the copied paths between the pinned commit and the tag; nothing to do when
    they did not move, else `release.py sync --apply` (catalogue and presets with `sync_golem_app.py <ref>
    --catalog-only`, `.golem`, the classifier, the factory content) and rewrite the tests that encode the old catalogue.
  - A new empty shell: through the golem-site session (`update_site.py --commit <tag> --snapshot …`), which also
    rebuilds the /the-golem demo; then golem-fm rereads its docs against the screen and stamps
    `frontend/src/content/docs/reviewed.json`.
  - New factory demos `factory-demos-vN`: point `sync_golem_previews.py` at it and run it, run `sync_golem_factory.py`,
    and `deploy/sync-demo-media.sh` **before** deploying.
  - A new golem-fx: `sync_golem_fx.py <ref>` (drawings, pedal presets, card rendering); `npm ci --omit=dev` in
    `backend/vendor/golem-visuals` when its `package-lock.json` changed; `release.py check` verifies golem-fx is the same
    in the browser and on the server.
- **Check.** The snapshot's golem.fm panel (its release, its uncommitted work, its doc pages to reread, the golem-fx it
  draws).
- **Pitfalls met.** Never copy by hand, never the catalogue alone outside `--catalog-only`, never from a worktree nor
  from an upstream with uncommitted files. The sounds are outside git and outside the image: forgetting
  `sync-demo-media.sh` deploys without them. `sync_golem_demo.py` refuses any commit but the shell's: demo and shell go
  together. A backend test that imports `async_session` at module level reaches the **development** database (data was
  lost on 2026-11-26): go through `db.async_session()`.
- **Not written yet.** Third-party libraries (npm, uv, the Docker image) are not tracked by `release.py`; nothing
  checks production automatically after a deployment; no changelog.
