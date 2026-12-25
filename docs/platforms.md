# Platforms — Linux, Windows, macOS

> **Status: PARTLY CODED** — Linux is the reference platform. Windows is coded and tested on a
> virtual machine and on real hardware. macOS was tried **once** on a real Mac (2026-11-04: install, first start,
> the TCC and "REAPER Preferences" traps fixed then); everything added since — mostly for Windows and Linux — was
> **ported blind on 2026-11-29** (no Mac at hand): every macOS path is proven only by tests with simulated outputs and
> by an on-demand CI job. macOS stays **REAPER-only** (the Golem Engine is not ported). The first session on a real Mac
> follows the ordered checklist in §8.

Related: [`installer.md`](installer.md) (the graphical installer on all three systems),
[`network.md`](network.md), [`rack-hardware.md`](rack-hardware.md), [`plugins.md`](plugins.md),
[`plugin-window.md`](plugin-window.md), [`troubleshooting.md`](troubleshooting.md).

## 1. One engine, three hosts

The same code runs everywhere: the bridge (`bridge/`), the app (`app/`), the REAPER scripts and
JSFX (`reaper/`). What differs per OS lives behind `sys.platform` branches, mostly in
`bridge/desktop_*.py` (`desktop_audio`, `desktop_midi`, `desktop_network`, `desktop_reaper`,
`desktop_macos`) and `provision/desktop.py` (the Windows/macOS launcher). Paths come from
`bridge/config.py`: `reaper_resource_dir()` is `~/.config/REAPER` on Linux, `%APPDATA%\REAPER` on
Windows, `~/Library/Application Support/REAPER` on macOS (`GOLEM_REAPER_RESOURCE_DIR` overrides).

| | Linux | Windows | macOS |
|---|---|---|---|
| Target | x86-64, apt, Python ≥ 3.12, glibc ≥ 2.38: Ubuntu 24.04 (reference) and 26.04, Debian 13, Linux Mint 22 (installed end to end in containers 2026-12-25; Debian 12 refused at the checks) | Windows 10 (build ≥ 19041) / 11 x64 | Apple Silicon (arm64) |
| Audio API | PipeWire / JACK / ALSA | ASIO (the card's **native** driver) | Core Audio |
| Plugin formats the core uses | LV2 (NAM LV2, x42 convolver — both compiled by the rack) | VST3 (official NAM `NeuralAmpModeler` 0.7.13, or the golem build 0.8.2) | VST3 (same) |
| REAPER hidden | Virtual X display (Xvfb, `provision/start.sh`) | Win32 window hiding (`provision/desktop_window.py`) | `open -j` + System Events |
| Launcher | `golem` (`provision/golem`) | `python -m provision.desktop` | `python -m provision.desktop` |
| Audio engines | REAPER, Golem Engine | REAPER, Golem Engine | REAPER only (`config/engines/ardour.json`: not on macOS) |

## 2. Installing

The normal path on every OS is the graphical installer ([`installer.md`](installer.md)).

**Linux.**

```sh
curl -fsSL https://raw.githubusercontent.com/Goldoralf/golem/main/provision/bootstrap.sh | bash   # or, from a clone: ./install-linux.sh
```

`provision/bootstrap.sh` checks the minimum (x86-64 is blocking, a system outside the tested ones is a warning,
`python3`, `curl`), fetches the latest release into `~/.cache/golem-installer/golem-<tag>`
(`GOLEM_REF` forces a tag, `GOLEM_SRC` uses a local tree), and starts the graphical installer, which
runs `provision/install.sh`. Without the GUI, from a clone: `./provision/install.sh`
(`--light` skips downloads, `--engine=<id>`, `GOLEM_PACKS=<list>`), then `provision/install-desktop.sh`
for the `golem` command and icons.

**Windows and macOS — graphical.** Windows: `irm https://raw.githubusercontent.com/Goldoralf/golem/main/provision/bootstrap.ps1 | iex`
(`provision/bootstrap.ps1`), or double-click `install-windows.cmd` in a clone. macOS: double-click
`install-macos.command` in a clone. Both install Python if needed (Windows) and open the installer.

**Windows and macOS — by hand,** from the repository root, REAPER closed, in a **writable** user
folder (presets, recordings and caches live under the project root, so not `Program Files` or
`/Applications`):

```text
python -m provision.desktop setup
python -m provision.desktop start
```

- `setup` creates `.venv`, installs `bridge/requirements.txt`, copies the scripts and JSFX into
  REAPER's resource folder and adds the `golem` OSC surface to `reaper.ini`. An existing user
  `__startup.lua` is kept as `__startup.golem-user.lua` and run before golem's scripts. On Windows,
  on first setup without audio settings, it pre-selects the **native** ASIO driver of a known card,
  recognised by its USB identity (`KNOWN_USB_ASIO`); otherwise it asks every non-generic ASIO driver whether its
  hardware is plugged in (`provision/desktop.present_asio_drivers`, CODED 2026-11-29) and takes it when exactly one
  answers — a MOTU, an iTwo… are found without a table. Generic drivers (ASIO4ALL, FlexASIO, ReaRoute…) are never
  preferred — see the pitfall in [`CLAUDE.md`](../CLAUDE.md). A card swapped later is handled at start by the bridge
  ([`gear-registry.md`](gear-registry.md) §4).
- `start` launches the bridge, then REAPER in the background, and opens
  `http://127.0.0.1:8770/app/`. Other commands: `server` (no window), `stop`, `restart`,
  `shortcuts`, `connect`, `autostart on|off|status`.
- The bridge log is `GoleM/logs/bridge.log` under REAPER's resource folder.
- If `sets/golem-set.rpp` is missing, the launcher opens an empty project rather than REAPER's last
  one.

**Environment variables (Windows/macOS).**

| Variable | Use |
|---|---|
| `REAPER_BIN` | Absolute path of the REAPER executable when it is not in its usual place |
| `GOLEM_FCB_PORT` / `GOLEM_MIDI_PORT` | A distinctive part of the native MIDI port name for the foot controller input / pedal output (never an ALSA `hw:` id). A USB foot controller can use `transport.port_match` in its descriptor instead ([`pedalboards.md`](pedalboards.md)). |
| `GOLEM_BIND` | `127.0.0.1` closes the bridge to the network (default `0.0.0.0`) |
| `GOLEM_ASIO_DRIVER` | Force an ASIO driver name (Windows) |
| `GOLEM_PORT` | Bridge port (default 8770) |

**Desktop audio settings.** **Settings ▸ Gear ▸ Soundcard ▸ Configure ASIO…** (Windows) chooses the driver,
input/output range, rate and buffer; the Dashboard changes the buffer up to 2048 samples. golem saves
the project (an untitled one goes to `sets/golem-set.rpp`, or a new `sets/golem-session-*.rpp`),
closes REAPER politely, writes `reaper.ini` after it exits (previous settings in
`reaper.ini.golem-audio.bak`) and restarts it, then reads back what the driver actually accepted.
Latencies shown are those **reported by REAPER** (or two buffers nominal when it reports none), not a
measured round trip. The xrun counter is a minimum: several events between two polls count as one.

**The sizes the ASIO driver accepts (Windows, CODED 2026-10-24).** Many ASIO drivers take REAPER's buffer size as a
suggestion and open their own (a Universal Audio Volt: 192 asked, 128 opened). The driver says what it accepts through
ASIO `getBufferSize(min, max, preferred, granularity)` — granularity −1 = powers of two between min and max, 0 = the
preferred size only, n > 0 = steps of n. `bridge/asio_probe.py` asks it **in a separate process and only while REAPER
is closed** (many drivers are single-client: opening one REAPER holds can cut the sound): once per driver, by the
launcher before it starts REAPER and by a buffer change while REAPER is down. The answer is kept in
`<runtime>/asio-buffers.json`; a size the driver replaced when REAPER opened is recorded there too (`refused`), so it
greys out even without a probe. The Dashboard and the Soundcard page grey out what the driver does not offer and add
the sizes it offers beyond golem's list (32 for the Volt: 8–2048, powers of two); a request for a refused size is
answered before REAPER is closed, with the sizes the driver offers. The reported input/output latency is larger than
the buffer (Volt at 128: 194 / 198 samples): converters and the driver's USB safety buffer, as the driver declares them.

## 3. Status per feature

✅ works and has been exercised · ⚠ coded, not proven on this OS · ❌ not available

| Feature | Linux | Windows | macOS |
|---|---|---|---|
| Installation | ✅ | ✅ (VM and real PC) | ⚠ run once on a Mac (2026-11-04); changed since, not rerun |
| REAPER launched and hidden | ✅ Xvfb | ✅ Win32 | ⚠ `open -j` + System Events; permissions never seen |
| Sound card | ✅ ALSA | ✅ ASIO, native driver preferred | ⚠ Core Audio, emulated in tests only |
| Card found at start (configured card absent, one other plugged → adopted, [`gear-registry.md`](gear-registry.md) §4) | coded 2026-11-29 (`monitors._linux_card_auto`) | coded 2026-11-29 (`_win_card_absent`) | ⚠ coded blind 2026-11-29 (`monitors._mac_cards`) |
| MIDI DIN ports follow the card (`desktop_midi.follow_card`) | by ALSA card | coded 2026-11-29 (driver → device inventory) | ⚠ coded blind 2026-11-29, by CoreMIDI port **name** |
| Round trip measured with a cable (Soundcard ▸ Measure latency) | ✅ ALSA (`bridge/roundtrip.py`) | ✅ ASIO by the tool; guided session not run ([`latency-windows.md`](latency-windows.md)) | ⚠ coded blind 2026-11-29, Core Audio (`bridge/roundtrip_coreaudio.py`) |
| Latency split on the Dashboard (buffers + card) | coded 2026-11-29 | coded 2026-11-29 | ⚠ with a cable measurement only (above) |
| Dropouts reset when a window opens (`/api/system/session-open`) | coded 2026-11-29 | coded 2026-11-29 | ⚠ same launcher code (`provision/desktop.open_window`) |
| MIDI foot controller and keyboards | ✅ | ✅ (hot-plug → `midi_reinit`) | ⚠ no real device seen |
| NAM / IR core | ✅ (plugins compiled by the rack) | ✅ parity measured | ⚠ CI render only |
| sfizz · Vital · AVL Drumkits | ✅ | ✅ installed (sfizz, AVL, Vitalium); see §5 for the catalog | ⚠ installer untested; Vitalium needs Rosetta |
| guitarix / Calf blocks | ✅ | ✅ through golem-fx or the golem JSFX clones (§5) | ✅ same, never loaded on a Mac |
| Organ (setBfree) | ✅ | ❌ | ❌ |
| E-piano (Dexed) | ✅ | ⚠ installed, never tried under REAPER | ❌ not installed |
| Looper, backing, stem separation | ✅ | ⚠ not in a full test pass | ⚠ never run |
| Golem Engine (Ardour-based, [`ardour-plan.md`](ardour-plan.md)) | ✅ | ✅ | ❌ not ported (decision 2026-11-29): never offered, never started |
| System ▸ CPU cores page (`bridge/cpu_cores.py`) | ✅ | coded 2026-11-19 | ❌ "cannot measure the cores on this system yet" |
| Engine kept off the busy cores (`cpu_tuning`, `win_cores`) | ✅ cores awake, threads pinned | coded 2026-11-29: cores the drivers leave alone | ❌ not applicable: macOS offers no core pinning (thread affinity is only a hint, not honoured on Apple silicon) |
| NAM capture of a plugin ([`plugin-capture.md`](plugin-capture.md)) | ❌ by design (captures are made on members' computers) | ✅ | ⚠ |
| Network: station / access point | ✅ | ✅ (mobile hotspot) | ⚠ addresses only; changes refused (501) |
| Start at boot / login | ✅ systemd + linger | ✅ Startup folder | ⚠ LaunchAgent never loaded |
| Launcher closes the REAPER golem left open | `provision/golem` (other code) | ✅ WM_CLOSE | ⚠ coded blind 2026-11-29: Apple Event "quit", only when `ps` shows a `sets/` project |
| Install screen phases | ✅ measured | ✅ measured (VM) | ⚠ coded blind 2026-11-29, Windows' durations |
| Uninstaller ([`uninstall.md`](uninstall.md)) | ✅ | ⚠ coded | ❌ not coded |
| REAPER update from the app | ✅ | ✅ (UAC prompt on the PC) | ❌ "not available on macOS yet" (`bridge/reaper_update.py`) |
| Plugin window ([`plugin-window.md`](plugin-window.md)) | ✅ filmed view | ✅ native window | ⚠ main REAPER window may reappear |
| CPU boost (Dashboard ⚡) | ✅ governor | ✅ "Performance" power plan | ❌ 501 (`perf_mode`) |
| VST Host block (any scanned VST/VST3/CLAP) | ⚠ coded, first-use bench test, window not tried on the rack (§6.1) | ✅ | ⚠ (AU-only plugins are not listed) |
| REAPER licence state (registered / evaluation) | file presence only | ✅ read from the window title | file presence only |

## 4. Known limits

- **REAPER licence path.** The licence entry writes into the REAPER resource folder of the OS
  (`reaper_license.path(C.reaper_resource_dir())`: `%APPDATA%\REAPER` on Windows,
  `~/Library/Application Support/REAPER` on macOS), the same function the installer uses.
- **REAPER's first start on Windows.** `setup` writes `verchk=0` so the "New Version Notification"
  modal does not block `__startup.lua`. The evaluation window of an unlicensed REAPER comes back at
  every start; it does not block golem.
- **Windows firewall.** REAPER opens its OSC port on all interfaces; the installer blocks inbound
  traffic to `reaper.exe` so nobody on the network can drive REAPER ([`network.md`](network.md) §4).
- **ffmpeg on Windows and macOS — FIXED 2026-12-25.** Until then nothing installed it, and it is not only preview
  encoding: take uploads (FLAC), the cut of long takes, auditions and demo renders, groove and kit previews, DI clips,
  re-amp, the listen mix, stem separation and the Golem Engine's takes and backing decode all need it. The installer
  now places a pinned copy in `native/ffmpeg/bin/` (`provision/golem_ffmpeg.py`, step "ffmpeg" of `desktop.py setup`;
  pins.json `ffmpeg`; release `ffmpeg-9.1` of golem-binaries): Windows x86_64 = the BtbN LGPL *shared* build
  (ffmpeg.exe, ffprobe.exe and their DLLs, ffplay removed); macOS = the martin-riedl.de static *release* builds (GPL),
  one binary per processor, chosen by `platform.machine()`. Both were checked for libmp3lame, opus and flac; the
  release also carries the signed source `ffmpeg-9.1.tar.xz` and `SOURCES.md`. A golem installed before gets it at the
  restart after an update from About (`_pending_ffmpeg`). If the download fails it is not fatal: each feature
  stops with "ffmpeg is not installed" (a take stays `no_ffmpeg` and is retried), and the heartbeat says
  `caps.ffmpeg: false` and drops the jobs that need it. golem looks in `GOLEM_FFMPEG_DIR`, `native/ffmpeg/bin/`, the
  PATH, then the usual install folders (`config.ffmpeg()`).
- **Windows not done:** golem update from the installer. The uninstaller is coded for Windows but not yet run on the
  Windows VM ([`uninstall.md`](uninstall.md)).
- **Windows / macOS DIN ports** (2026-12-25): with no port chosen in Soundcard ▸ MIDI IN / OUT, golem uses the active
  card's DIN port when the card has exactly one (`desktop_midi.card_default`); a choice made on screen always wins.
- **Windows ASIO channels** (2026-12-25): the first setup and every switch to another driver open **all** the
  driver's inputs and outputs (`desktop_audio._open_all_channels`, read with REAPER closed); before, only 1-2 were
  opened. Switching back to the same driver keeps the range set by hand.
- **Not on Windows / macOS:** the bridge restart button (restart the launcher), Lock down, the stall bench before a new
  plugin plays, the NAM played-level correction (all amps to −18 LUFS — levels differ from Linux), the `golem doctor`
  wrapper (run `python tools/doctor.py`). Windows has no mDNS `.local` name; macOS has no automatic access point.
- **macOS needs permissions** that have never been seen in practice: Automation / System Events
  (hide REAPER, quit it politely), Accessibility (closing REAPER's audio-device dialog for capture
  benches), Microphone for REAPER, and Gatekeeper quarantine on downloaded plugins. The installer
  installs Rosetta before PawPaw (Vitalium), whose package declares x86-64 only; if Rosetta is
  refused, Vitalium is skipped and the installer says so. No signing or notarisation.
- **macOS plugin cache names** for AU/CLAP on Apple Silicon are assumed, not read; a wrong guess
  only means a re-scan per capture.
- **Rig health on macOS:** CPU and RAM come from `host_statistics` / `sysctl` (`bridge/desktop_macos.py`);
  temperature is absent and reported as such.
- **macOS card switch at start (CODED BLIND 2026-11-29).** The rule is Windows' and Linux's (gear-registry §4). Its
  inputs are guesses until a Mac confirms them: the interface inventory reads `coreaudio_device_transport` from
  `system_profiler -json SPAudioDataType` (`desktop_audio._coreaudio_scan`, kept: `usb`, `thunderbolt`, `firewire`,
  `pci`), and "absent" means REAPER did not open the configured device (`cards.mac_opened_input`) and the inventory does
  not list it. A device plugged in but not opened never switches. The DIN ports follow by name: a CoreMIDI port belongs
  to an interface when its name contains the Core Audio device name (`desktop_midi.mac_card_ports_from`, 4 characters at
  least) — if CoreMIDI names them otherwise, nothing moves and the ports stay listed as USB devices, as before.
- **macOS cable measurement (CODED BLIND 2026-11-29).** `bridge/roundtrip_coreaudio.py` — the decisions of
  [`latency-windows.md`](latency-windows.md) with these differences: the card is the Core Audio device golem plays on,
  and the input and output must be that same device (refused on `<default system devices>` or two devices); PortAudio is
  asked to set the device to 48 kHz and to the size measured, and to **refuse** a sample-rate converter
  (`CoreAudioSettings(change_device_parameters=True, fail_if_conversion_required=True)`) — the device may keep 48 kHz
  afterwards; Core Audio is multi-client, so "busy" only means REAPER is running; results go to
  `config/cards/coreaudio/<device>.json`. **The microphone permission (TCC)**: without it, Core Audio hands the
  measuring process pure digital silence instead of an error — the test tone says so in plain words. Which app macOS asks
  about (Terminal, golem.app, Python) is not known yet. `sounddevice` 0.5.6 is installed on macOS for this (its universal2
  wheel carries PortAudio with Core Audio).

## 5. Blocks without a plugin per OS

Each desktop OS has a translation table: [`library/catalog/effects-windows.json`](../library/catalog/effects-windows.json)
and [`library/catalog/effects-macos.json`](../library/catalog/effects-macos.json), read by
`reaper/Scripts/golem_rig.lua` (`DESKTOP_TABLE`) and `bridge/blockstatus.py`. The table is
**complete**: every catalog block type is either in `effects` (mapped to an exact scanned plugin name,
or `unsupported` with a reason) or in `unmapped`. `unmapped` gives each remaining type a `family`
saying where its code comes from — `core` (NAM/IR core), `reaper-jsfx`, `golem-jsfx`,
`reaper-plugin` (shipped with REAPER), `no-plugin` (a service block), `installed-plugin`, or
`untested`. An entry under `effects` switches the block to strict desktop resolution; `unmapped` is
documentation that the code does not read. For an `unsupported` block, `blockstatus.candidates()` returns
no plugin name, so the block reports itself unavailable on this OS instead of loading the wrong DSP.

**golem-fx comes first (CODED 2026-11-15).** The installers place golem-fx (0.6 since 2026-11-17) on all three OS
([installer.md](installer.md) §2, Pins). A type that golem-fx plays (`golem_fx` in
`library/catalog/effects-golem-engine.json`) and whose VST3 REAPER has scanned skips this table entirely:
`golem_rig.lua` `apply_golem_fx` runs **before** the OS table and the table leaves those types alone (plugin, knob
names, `unsupported`); `bridge/rig.py` `_engine_safe_types()` looks for the bundles in `golem_fx_dirs()` (Windows:
`%LOCALAPPDATA%\Programs\Common\VST3\GoleM`, `%LOCALAPPDATA%\Programs\Common\VST3`,
`%CommonProgramFiles%\VST3`; macOS: `~/Library/Audio/Plug-Ins/VST3`, `/Library/Audio/Plug-Ins/VST3`; Linux: `~/.vst3`,
`/usr/local/lib/vst3`, `/usr/lib/vst3`), and `bridge/blockstatus.py` judges such a block by its golem-fx plugin. So
the golem-fx-only blocks (Met, Emet, Shem, Tape…) play on Windows and macOS once installed, and the JSFX and
third-party mappings below stay as the fallback when golem-fx is missing.

**Unsupported (no plugin) — Windows (3):** `detune` (guitarix absent, quarantined anyway), `pitch-correct`
(x42-autotune absent; ReaTune, shipped with REAPER, was measured on 2026-10-22 to expose **no** automatable parameter —
Bypass, Wet, Delta only, key / scale / correction live in its state — so no parameter mapping is possible; it was decided
not to build a pitch corrector: too much CPU), `freeze` (CLAP not built for desktop; dropped). On 2026-10-22 the
three wahs, every Calf block, `octaver`, `vibrato`, `eq-graphic`, `limiter` and `delay-echo` left this list (in-house
JSFX, below), and the three `surge-*` blocks got a real mapping onto the Surge XT Effects VST3 (§5.1).

**Unsupported (no plugin) — macOS (2):** `detune` (guitarix has no macOS build; quarantined); `freeze`. Surge XT is a
`manual` pin on macOS (signed dmg); the `surge-*` mapping is the same VST3, unverified on a Mac.

### 5.2 NAM 0.7.15 built by golem — A2 captures on Windows and macOS (CODED 2026-10-22, measured on Windows)

The official NeuralAmpModeler 0.7.14 / 0.7.15 read A2 captures (`architecture: SlimmableContainer`) but publish **no
binaries**; 0.7.13, the last release with binaries, lets an A2 capture pass the guitar through dry. Every component is
permissively licensed (plugin and core MIT, iPlug2 zlib-like, VST3 SDK MIT, Eigen MPL-2), so golem builds the
upstream tag **unchanged** on GitHub Actions (fork `Goldoralf/NeuralAmpModelerPlugin`, the project's own
`build-native.yml`) and publishes the result as a release of the **public** repository `Goldoralf/golem-binaries`
(`nam-0.7.15-golem` — a release of the private golem repository answers 404 to an installer that is not signed in to
GitHub, 2026-10-23), pinned by
sha256 in both `pins.json` (`nam_golem`). The official 0.7.13 installer stays the owner of the plugin (registry
entry, uninstall); the elevated step then replaces **only the official 0.7.13 DLL** (recognised by its sha256) and
writes a witness (`golem-nam-version.txt` in the bundle on Windows, `.golem-nam-version` next to it on macOS, where a
file inside would break the signature; the macOS bundle is ad-hoc signed). A NAM someone installed themselves is
left alone. `rig.nam_unreadable()` reads the witness: with 0.7.15 present the A2 refusal is lifted, on the machine and
in the heartbeat golem.fm reads. The 0.7.15 state keeps the same header (magic, version, model, IR) plus one
parameter, `Slim` (the size an A2 capture plays at, default 0 = smallest): golem_rig accepts the "0.7.15" state and
sets `Slim` = 1 (the whole capture, as the Linux rack plays it).

Measured on the Windows dev box (bench REAPER, the same `nam_state_with_files` path as the engine): the official
`A2.nam` example through 0.7.13 → output minus input RMS 0.010 for a 0.157 input (dry); through 0.7.15 → **0.242**
(transformed); an A1 WaveNet capture gives the same result on both (0.287). macOS: built, pinned and installed by
`install-system.sh`, **not verified on a Mac** (unsigned, unnotarized; ad-hoc signing in the script). Pitfall met on
the way: REAPER resolves a VST3 by its class ID, so two NAM builds cannot be compared side by side in one REAPER —
the bench measured 0.7.15 only once it replaced 0.7.13.

**0.8.0 (CODED 2026-12-07, not measured on Windows or macOS).** Same recipe: upstream tag `v0.8.0` (no binaries
published either), built unchanged by the project's own `build-native.yml` on the fork (Windows: run 47873172116; macOS: run 47894389457, on an Intel runner because no arm64 runner was free — the bundle is universal), published as
`nam-0.8.0-golem`. Read in the source before pinning: the state keeps the same header (magic, version, model path, cab
path, then the parameters, `IRToggle` keeping its name), so `nam_state_with_files` accepts "0.8.0"; a WAV cab keeps the
legacy −18 dB at 48 kHz that `NAM_IR_COMP_DB` compensates (0.8.0 now loads the cab through NeuralAmpModelerCore and
says so in a comment); the new error message boxes open only from the plugin's own file buttons, never on a state
restore. New in 0.8.0: stereo-output models, a fix for data races while a model is loaded and staged, core 0.6.0. The
Windows installer now also replaces the DLL of the golem 0.7.15 build (`upgrades_sha256`), keeping the official 0.7.13
copy it saved the first time; macOS replaces any golem build whose witness differs from the pin. **To do on the
Windows box**: the same A1 / A2 measurement as 0.7.15, and the level of a patch with a cab (the gain law changed
shape: the IR's own rate instead of the host's).
**0.8.1 (CODED 2026-12-09, measured on Windows 2026-12-10; not measured on macOS).** A bug-fix release: upstream changes only the version
number and the NeuralAmpModelerCore submodule (0.6.0 → 0.6.1: prewarming fixed for linear models, faster for
sequential ones). No plugin source, state or parameter changed, so `nam_state_with_files` accepts "0.8.1" with the
same surgery. Built by the same recipe in one run (48184457323, branch `golem-mac-v0.8.1` = tag `v0.8.1` with only the
macOS runner changed; the Windows job builds the tag's source too), published as `nam-0.8.1-golem`. The Windows
installer also replaces the DLL of the golem 0.8.0 build (its sha256 is added to `upgrades_sha256`); macOS replaces any
golem build whose witness differs.

**0.8.2 (CODED 2026-12-15, not measured on Windows or macOS).** Upstream fixes a CPU regression of A2 captures
(Lite and Full), worst at small buffers: NeuralAmpModelerCore 0.6.1 → 0.6.2 makes an A2 reset allocation-free and
copies less convolution history. The plugin source changes only `_ProcessInput` (the same input average, written
without clearing the buffer first; a silent buffer when no input channel is connected) and the version number:
same state, same parameters, so `nam_state_with_files` accepts "0.8.2" with the same surgery. Upstream publishes
binaries again for this release; golem keeps its own build for one recipe across versions (branch
`golem-mac-v0.8.2` = tag `v0.8.2` with only the macOS runner changed, run 49507255569), published as `nam-0.8.2-golem`.
The Windows installer also replaces the DLL of the golem 0.8.1 build (its sha256 added to `upgrades_sha256`).

**Measured on the Windows dev box (2026-12-10, 0.8.1 over the golem 0.7.15 build).** Offline renders in an isolated
bench REAPER (`tools/check-native-nam.py`, a 440 Hz tone, a unit-impulse IR):

| Case | Result |
|---|---|
| A1 WaveNet (the tool's example model) | plays; relative difference to the IR-only render 0.71 |
| A2 capture (`fender-super-reverb-…-a2.nam`) | plays the whole capture, not dry; difference 1.08 |
| IR-only instance, IR at 48 kHz, engine at 48 kHz | **−18.0 dB exactly**: `NAM_IR_COMP_DB` = +18 dB is right |
| same, IR at 44.1 / 96 kHz | +0.36 dB / 0.00 dB: the level no longer depends on the IR's rate |
| same, IR at 48 kHz, engine at 44.1 / 96 kHz | **−18.0 dB** both: the law no longer follows the engine's rate |

So 0.8.x applies a **fixed** −18 dB. `golem_rig` used to compensate `18 + 20·log10(engine rate / 48000)` dB for every
version (the 0.7.x source's law, never measured off 48 kHz): under 0.8.x that put a cab **6 dB too loud on a 96 kHz
card** and 0.7 dB too quiet at 44.1 kHz. Since 2026-12-10 the compensation reads the version from the plugin's state
(`nam_ir_comp_db_for`): +18 dB fixed for 0.8.x and later, the old law kept for 0.7.x. Only the REAPER engine is
concerned (Linux plays x42's convolver; the Golem Engine does not go through this code). The renders ran at those rates
offline, not on a card set to them.

**An update upgrades NAM since 2026-12-10.** Before, only the graphical installer ran the elevated `-Nam` step, so an
updated Windows rack stayed on its 0.7.15 or 0.8.0 build. `setup` and the restart after an update now run it with one
Windows prompt when the installed NAM is one golem replaces ([update.md](update.md) §3 bis, `provision/nam_vst3.py`).

### 5.1 Surge XT Effects on desktop — measured 2026-10-22

The Windows VST3 (`Surge XT Effects.vst3`, 1.3.4, installed per user by `provision/surge.py` into
`%LOCALAPPDATA%\Programs\Common\VST3\GoleM`, GPL-3, pinned by sha256) exposes **17 parameter slots**: `FX Type`
is a **normalised** 0..1 parameter over 29 types (Delay, Reverb 1, Phaser, Rotary, Distortion, EQ, Frequency Shifter,
Conditioner, Chorus, Vocoder, Reverb 2, Flanger, Ring Modulator, Airwindows, Neuron, Graphic EQ, Resonator, CHOW,
Exciter, Ensemble, Combulator, Nimbus, Tape, Treemonster, Waveshaper, Mid-Side Tool, Spring Reverb, Bonsai, Audio
Input — index/28), and the other slots **change name with the type** (Spring Reverb: Reverb Size, Reverb Decay, Reverb
Reflections, Reverb HF Damping, Modulation Spin, Modulation Chaos, Modulation Knock, Output Mix). Two traps, both
measured in a bench REAPER: the names refresh only after the next audio block, and the plugin **re-initialises its
parameters** after a type change — values written in the same tick are wiped (Size 0.95 read back 0.50). Hence the OS
table carries `fx_init: {"FX Type": 26/28}` (golem_rig applies it instead of the static FX_INIT, whose raw 27 lands on
"Audio Input" here) and `late_params: true`: `apply_block_params` queues the block and `flush_late_params` re-applies
its parameters 0.35 s after the build, by name, once the plugin is settled. Bench: Size 0.95 → a reverb tail (RMS
0.007 at 1–3 s), Size 0.05 → none. The catalog's `Wet` (mix) is REAPER's own wet knob and needs no mapping. On macOS
`limiter`, `pitch-correct` and `eq-para` resolve to x42 LV2 plugins the user installs.

**Untested on both (`unmapped`, family `untested`):** `ep` (Dexed), `organ` (setBfree), `pads`
(ReaSamplOmatic5000); `piano` (sfizz) on macOS only. **`piano` plays on Windows (CODED 2026-10-22):** the table
maps it to `VST3i: sfizz (SFZTools)` — sfizz 1.2.3 is installed by `install-system.ps1 -Sfizz`, and golem_rig loads
the `.sfz` through sfizz's VST3 state (`sfizz_vst3_set_file`, measured at render on 2026-10-11, see
[`drums-kit.md`](drums-kit.md) §8). The Windows installer now offers the piano pack (Salamander Grand v3, 450 MB,
`installer/desktop_steps._sound_piano`, same URL and pinned checksum as Linux). macOS keeps `untested` with a
reason that says so: the same VST3 path is coded, no Mac has played it. **Measured on the live Windows rig
(2026-10-22 15:17):** `factory-chill-jazz` rebuilt with the pack present — golem_rig logs `(sfizz VST3) vst_chunk sfzFile ->
true (état v5, fichier SalamanderGrandPiano-V3+20200602.sfz)` — then a five-note chord sent by the `midinote` dev
command (golem_apply: the lane's input is switched to REAPER's virtual keyboard for the note and put back) peaks at
**−32 dB** on the Keys track, against −154 dB at rest. Note for a bench: a separate REAPER (`plugin_capture.bench_run`)
could NOT instantiate sfizz that day while the live REAPER did — the bench is not the proof for shell VST3 plugins.

**Played by an in-house JSFX (CODED 2026-10-22):** a Linux block whose plugin has no desktop build is cloned
as a golem JSFX that keeps the Linux plugin's parameter **names, ranges and meaning**, so a preset made on Linux
plays unchanged: the OS table only names the file (`"plugin": "JS:golem/<file>"`), golem_rig resolves each knob by
slider name and writes it raw. The JSFX also keeps the plugin's **native defaults**: the rig writes only the
parameters a preset names, so an unnamed one plays the plugin default on both sides.

Catalogue v48 (2026-11-15) retired `delay-tape`, `eq-para`, `phaser` and `delay-echo` in favour of golem-fx pedals
(docs/golem-fx-migration.md §1 bis): their JSFX (`golem_tapedelay`, `golem_eq`, `golem_phaser`, `golem_echocat`) left
with them.

| Block | Linux plugin | Desktop JSFX | Where |
|---|---|---|---|
| `reverb-shimmer` | GxShimmizita (guitarix) | `golem_shimmer.jsfx` — its parameter names, ranges and native defaults; the same public idea (8-line FDN reverb, a pitch shifter in every feedback line), our own code: close, not identical — check levels by ear | Windows, macOS |
| `grit` | — | none since catalogue v51 (2026-11-21): golem-fx's Grit (gfx-grit) plays the block on every system and engine; `golem_grit.jsfx` and Prisma no longer play it ([golem-fx-migration.md](golem-fx-migration.md) §4) | — |
| `wah` | Gxgcb_95 (guitarix, Cry Baby GCB-95) | `golem_wah.jsfx` — `Wah` and `Volume` (the slider spans −20..+20 dB to stay symmetric, the catalog writes −20..+4); the GCB-95's 4th-order filter was **evaluated at 48 kHz for seven pedal positions** (peak frequency 408 → 1736 Hz, Q 3–8.5, peak +19 dB, −3 dB below the peak, dc-blocker 228 Hz) and those facts drive a TPT state-variable filter (resonant lowpass + bandpass); same log, inverted pot law. Bench 2026-10-22: noise through the JSFX peaks at 401 / 1198 / 1796 Hz for Wah = 0 / 0.5 / 1 against 408 / 1222 / 1736 expected (±3 %) | Windows, macOS |
| `wah-color` | GxWahwah (guitarix colwah: Colorsound, Dallas, Foxx, Jen, Maestro, Selmer, Vox V847) | `golem_colwah.jsfx` — `MODEL`, `WAH`, `FREQ` (alien LFO in BPM), `WET_DRY` (native default 50), `MODE` (manual / auto / alien); each model's filter evaluated the same way (its own dc-blocker, pot law, auto-mode bounds and inversion read in the Faust sources). Bench: Vox manual WAH 0.5 → 932 Hz (947 expected), Foxx WAH 0.9 → 444 Hz (450). Maestro keeps guitarix's +43 dB resonance | Windows, macOS |
| `autowah` | GxAutoWah (guitarix dunwahauto) | `golem_autowah.jsfx` — the envelope follower of dunwahauto (instant attack, `exp(-10/fs)` release) pushes the GCB-95 filter; `Wah` = sensitivity (position = level × 20 × Wah, bounded), as the catalog promises — **the Linux plugin has no parameter at all** (its `Wah` port belongs to the manual GxWah of the same bundle), so on Linux this knob was a silent no-op | Windows, macOS |
| `chorus` | Calf Multi Chorus | `golem_chorus.jsfx` — Calf's 12 parameters with native defaults (`Dry Amount` 0.5, raised to 1.0 by golem_rig's FX_INIT as on Linux); N voices on one delay line (`Min Delay + Mod Depth × (1 + lfo) / 2`), voice phase spread and Overlap slicing as in Calf's sine_multi_lfo, Stereo Phase on the right channel, sum × 1/√N through two summed RBJ band-passes (Center Frq 1 / 2, Q). Bench 2026-10-22: one voice, Mod Depth 0.1 ms, rate 0.01 Hz → autocorrelation peak at 245 samples (244 expected: Min Delay + Mod Depth / 2 + 2) | Windows, macOS |
| `tremolo` | Calf Pulsator | `golem_tremolo.jsfx` — Timing (Hz by default, as Calf's `PERIODICAL_DEFINITIONS(2)`), BPM / ms / Frequency / Host BPM, Mode (Sine, Triangle, Square — Calf's two saws are not in the catalog), Modulation, Offset L / R (native 0 / 0.5: the right channel is a half-cycle off, as on Linux), Pulse Width; Calf's level law `in × (lfo/2 + mod/2) + in × (1 − mod)`. Bench: the envelope of noise modulates at the set Frequency | Windows, macOS |
| `octaver` | Gxoc_2 (guitarix, Boss OC-2) | `golem_octaver.jsfx` — `DIRECT`, `OCTAVE1`, `OCTAVE2`; the pedal's architecture (input low-pass, flip-flop divider on zero crossings, the divided square switches the filtered signal, one low-pass per octave); guitarix's three filters evaluated in `oc_2.lib` (−3 dB at 830 / 470 / 210 Hz, 3rd order), pre-gain 1 + 10/2.7 on the direct path too. Bench 2026-10-22: a 220 Hz sine gives a dominant 110.2 Hz on OCTAVE1 and 55.1 Hz on OCTAVE2 — the second flip-flop is clocked on the first octave's own zero crossings (clocked on the input, 3f/4 dominated) | Windows, macOS |
| `rotary` | Calf Rotary Speaker | `golem_rotary.jsfx` — Speed Mode 0..5 (Off / Chorale / Tremolo / Hold / ModWheel / Manual), Tap Spacing, Tap Offset, FM Depth, Treble Motor, Bass Motor, Mic Distance, Reflection, AM Depth, Input / Output Gain (Calf's default output is ×2); Calf's structure — mono `atan` into a delay line, treble rotor = three Doppler taps + reflections, damper, AM, 2 kHz band-pass; bass rotor = one tap, AM, 800 Hz low-pass; quadrature per channel, Mic Distance mixes the mics; speeds 48→400 / 40→342 rpm with Calf's ramps (rotors start fast and ramp, as Calf). Bench: at 400 / 342 rpm the envelope of noise beats at 6.67 Hz (treble AM) and a 200 Hz sine carries ±5.6–6.0 Hz Doppler sidebands from the bass rotor (5.7 expected; without FM the bass rotor does not modulate the amplitude, in Calf either) | Windows, macOS |
| `limiter` | x42-dpl (Digital Peak Limiter) | `golem_limiter.jsfx` — Input Gain, Threshold (slider −30..+30 to stay symmetric; the catalog writes −30..0), Release Time; a 64-sample look-ahead (declared as PDC) with instant attack and exponential release, plus a hard ceiling. Windows only: macOS resolves the x42 LV2 the user installs. Bench 2026-10-22: a 0 dBFS sine with Threshold −12 dB comes out at −12.0 dBFS, never above; the gain ramps down over the look-ahead (65-sample window), no step | Windows |
| `vibrato` | GxTubeVibrato (guitarix) | `golem_vibrato.jsfx` — SineWave, Depth, Speed (**Hz**, 0.1–14, default 3 — the catalog said 0..1 and is corrected), Drive, Output; gxtubevibrato.dsp's delay curve `(5 + 5·lfo) ms × Depth` between two soft tube stages, one band instead of four. Bench 2026-10-22: a 200 Hz sine at Speed 5 Hz, Depth 1, triangle LFO alternates between 190 and 210 Hz — exactly f0 × (1 ± Depth × 5 ms × 2 × Speed); the tube stage is unity at small signal (the first draft added +19 dB) | Windows, macOS |
| `eq-graphic` | GxGraphicEQ (guitarix) | `golem_geq.jsfx` — G1..G11 (slider −30..+30, native −30..+20, catalog ±12) on guitarix's eleven octave bands (filterbank edges 44…18110 Hz): an RBJ one-octave bell per band in cascade, shelves at both ends. Bench 2026-10-22: G6 +12 dB lifts 1 kHz by 12.7 dB against 250 Hz. The review caught a double memory offset that made the left-channel states of G1–G3 overwrite the gain memory (a thump on every parameter write) — fixed before shipping | Windows, macOS |

The rule (PROPOSED for the remaining blocks): clone a Linux-only block as a JSFX when its parameters can be
reproduced honestly in EEL2 — the factory then plays everywhere without forking a preset per OS. The candidates by
factory weight were `reverb-shimmer` (9 factory objects) and `grit` (7), both done; next are wah, autowah,
octaver, chorus, phaser, tremolo, rotary, spring (2–4 each). `tests/test_portable_jsfx_blocks.py` keeps catalog, tables and JSFX
in agreement and runs a Windows recall through the real engine. The engine-stall bench
(`tools/check-block-stall.py`) is run on every clone before it ships: measured 2026-10-22 on the Windows dev box
(REAPER 7.27, live rig, 8 switch-ons each), the four clones never stalled the engine (≤ 3 ms, witness 2 ms).
**Corrected the same evening:** `golem_shimmer` and `golem_tapedelay` carried an exponent literal (`1e-15`) that EEL2
does not parse — both had been passing audio **dry** since they shipped (`docs/pitfalls/jsfx.md`). Fixed, and now
measured by render: a burst through the shimmer at DRYWET = 1 leaves a tail (RMS 0.0023 at 1–1.8 s), through the
tape delay too (0.0071). The wah family bench below was written against that trap.

**Installed for these mappings (2026-10-22):** until then nothing installed the Dragonfly reverbs or Proteus on
Windows although the table named them — on the dev box 45 of the 47 factory objects lacked a reverb. The Windows setup
now installs Dragonfly Hall, Plate and Room (VST3, per user, `provision/dragonfly.py`), the installer's elevated step
installed Proteus (`install-system.ps1 -Proteus`). On macOS the elevated step installs Dragonfly since 2026-11-04 (`install-system.sh --dragonfly`, pinned in
`provision/macos/pins.json`): the first real Mac test found the reverb silent on ~45 factory presets without it.
**2026-11-15:** Proteus and Airwindows TapeDelay2 left the installers on all three OS — their blocks (`boost`,
`delay-tape-aw`) were retired in catalog v48 (`docs/golem-fx-migration.md`).
**2026-11-27:** Dragonfly left the installers too (Windows `provision/dragonfly.py` deleted, macOS `--dragonfly`
removed), with the ZamAudio and Spectral Compressor manual pins on macOS: golem-fx plays `reverb`, `reverb-plate`,
`reverb-room`, `granular` and `spectral-comp`. The ZamGrains and Spectral Compressor names stay in the tables below as
the fallback a machine plays when it has the plugin and not golem-fx. **2026-11-30:** the three Dragonfly rows left both
tables (`effects-windows.json` revision 12, `effects-macos.json` revision 7; the types are now under `unmapped`,
family `installed-plugin`, golem-fx): nothing installs Dragonfly any more, so the row pointed at an absent plugin.

**Mapped on both:** the NAM-based `pedal-nam`, `preamp-nam`, `comp-nam`,
`granular` (ZamGrains), `spectral-comp`, `stretch`, and the MDA
`ringmod`, `bitcrusher`, `rezfilter` (`boost`, `pitch-spectral` and `delay-tape-aw` were retired in catalog v48).

## 6. The VST Host block

On desktop systems a lane can host any plugin **this REAPER** has scanned. In the Designer, open the
lane's add drawer, then **VST Host** (`app/designer-vst-host.js`; routes `/api/vst-host/*` in
`bridge/routes_content.py`, refused on Linux). The picker lists every VST, VST3 and CLAP plugin
REAPER knows, including user-configured paths (`vst_list` command), with filters for
instrument/effect (from REAPER's `VSTi`/`VST3i`/`CLAPi` prefix), format and vendor (guessed from the
name, may be missing). AU-only plugins are not listed. Several VST Host blocks can share a chain.

- **Parameters.** Opening the block lists the parameters its REAPER instance exposes; search by name
  or index, **Saved only** limits to stored ones. `MIDI CC` parameters are hidden and excluded from
  **Capture all**. The first change stores the current value as the block's base and writes the new
  value to the active scene. **Capture all** stores every exposed value in the base (a plugin with
  thousands of parameters makes the preset grow accordingly). Scene switches re-apply values at
  runtime without re-instantiating the plugin.
- **Native state.** **Open plugin window** opens the original UI in a floating REAPER window
  ([`plugin-window.md`](plugin-window.md)). Back in the Designer, golem captures the instance's
  native VST/CLAP state (including a preset loaded in its window) and stores it with the block;
  recalling a patch re-applies that state before the scene knobs. **Capture all** forces the capture.
  Surge XT is excluded from native capture: reading its large state crashes REAPER.
- **Missing plugin.** If the plugin is uninstalled, the block stays in the preset, REAPER cannot
  instantiate it, and `presets/.golem-rig.log` names the missing plugin.

### 6.1 On Linux

> **Status: CODED (2026-11-09), not yet tried on the rack with a real plugin window** — validated by the maintainer the
> same day. The block was refused on Linux in five places (`get_effects`, `/api/vst-host/plugins`, `/api/vst-host/open`,
> `blockstatus`, `golem_rig.lua` `DESKTOP_FX`). No technical reason was written down; the remembered one is "fewer
> proprietary plugins on Linux". The rack itself scans hundreds (VST3/CLAP: Surge XT, Vital, Dexed, LSP, ZAM,
> Dragonfly, BYOD…), so the block opens on Linux, in three lots.

1. **Open the block.** The refusals are lifted (`/api/vst-host/open`, the native-window path, stays Windows/macOS).
   The picker lists the VST, VST3 and CLAP plugins REAPER scanned, from REAPER's own scan paths (LV2 stays out — a
   later step). The list is for **new** plugins (decided the same day): golem's own plugins (vendor "golem": Freeze, the
   capture plugin) are never listed, and a plugin the catalogue already plays as a block (`effects.json` and the
   desktop tables, matched by bare name — `routes_content._catalog_plugin_blocks`) is marked `block` by
   `/api/vst-host/plugins` and shown folded at the bottom ("N plugins golem already uses"): a tap adds the **golem
   block** (its settings, its presets), the small **VST** chip still adds the plugin itself (Surge XT Effects holds
   more than the spring reverb golem uses). This applies on every OS. The **versions of one tool** are one row (`app/vst-host-model.mjs` `variantOf`): LSP
   publishes a plugin per channel layout and band count ("Compressor Mono / Stereo / LeftRight / MidSide",
   "Parametric Equalizer x16 Stereo") — 176 rows for 54 tools on the rack. A tap adds the Mono or Stereo version as the
   lane is mono or stereo, the smallest band count; "+N" unfolds the others (L/R, M/S, x32…). "Sidechain …" stays a
   tool of its own. **Open plugin window** uses the **filmed view** of [`plugin-window.md`](plugin-window.md) — the
   `plugin_window` action already targets any `golem:<id>` FX; `app/page-designer.js` `openPluginWindow(id, '', 'vst')`.
   When the window closes with a changed state, the page captures the native state (`/api/vst-host/state`,
   `applyHostState`) into the patch — the same capture as on Windows/macOS — even if the drawer was closed meanwhile.
   Reading the state of **Surge XT** is skipped in `plugin_window` too (the `vst_state` guard: its large chunk crashes
   REAPER): its window opens, its edits are not captured. The NAM capture of a plugin stays Windows/macOS
   (`vst_capture: false` in `/api/effects`): its card is shown greyed with that reason.
2. **Knobs.** A row of up to 8 knobs the musician picks from the plugin's parameters (`/api/vst-host/params`), on one
   row (1024×600). They live on the block (`block.knobs = [{i, name}]`, so a shared patch carries them); a value is the
   normalized `p<i>` of `block.params` or of the scene (the existing `setHostParam` path), shown in %. The choice is
   also remembered **per plugin** in `config/vst-knobs.json` (local state; `GET/POST /api/vst-host/knobs`) and given to
   the next block of the same plugin. A knob takes the expression pedal (`exp2 = {block, param: "p<i>", min: 0, max: 1}`):
   `golem_rig.lua` publishes the knobs in `.livemap.json` (`p<i>`, range 0–1) and /live names the knob, not `p12`.
3. **Bench test on first use** (`bridge/plugin_trial.py`). A plugin never tried on this rack is kept out of the rig
   (`rig._drop_quarantined`, said in the log) and loaded in a separate REAPER: its own `-cfgfile` folder, dummy audio
   (`linux_audio_mode=2`), the rack's virtual screen (never the user's), the machine's licence and plugin caches. The
   track is armed like a rig track (`I_RECMODE = 2`) — otherwise REAPER renders its FX ahead and a stall goes unseen.
   A JSFX meter placed before the plugin records the longest gap between two audio blocks while the plugin is switched
   on and off four times. Verdicts, kept per plugin in `config/vst-trials.json` (local state): REAPER crashed, froze
   (15 s without a sign of life), or the audio stopped longer than **50 ms** → refused (`quarantine`, the measured
   reason in `detail`); otherwise the draft is re-applied (`recall.reapply_sandbox`) and the block plays. A plugin
   that does not load (uninstalled, stale name) gets no verdict. Meanwhile `blockstatus` says `reason: "trial"` and
   the Designer re-reads it every 2 s. `GOLEM_VST_TRIAL=0` turns the bench off (the test suite does).
   **Calibrated on REAPER 7.82 (2026-11-09):** background 12 ms (ReaEQ, ZamComp, Surge XT, ~8 s per plugin); a JSFX
   that blocks its audio thread 67 / 83 ms is read 67 / 83 ms. **Not proven:** ReaPitch, measured freezing the live
   engine 435 ms in September, read 12 ms on this bench — its freeze needs conditions the bench does not reproduce
   (real input, its settings). The bench catches crashes, freezes and stalls in a plugin's processing; the catalogue
   quarantine stays the answer for what only the live rig shows.

### 6.2 Installing a plugin, and letting REAPER see it

> **Status: CODED (2026-11-09)**, all three OSes; the restart is not tried on Windows/macOS from this button.

golem keeps **no list of plugin folders of its own**: only REAPER's counts — the block can only add what REAPER can
load, and the picker already reads REAPER's inventory (`EnumInstalledFX`), user-added paths included. A second list
could only drift. What the drawer adds:

- **Where to install plugins** (`GET /api/vst-host/folders`, not readable from the LAN: absolute paths) shows the folders
  REAPER scans here: those of `reaper.ini` when set (`vstpath*` for VST/VST3, `clap_path_*` for CLAP — key names read in
  the REAPER 7.82 binary), otherwise its defaults for the OS (Linux: `~/.vst3`, `~/.clap`, `~/.vst` and their
  `/usr/lib`, `/usr/local/lib` twins; Windows: `Common Files\VST3` / `\CLAP`; macOS: `…/Audio/Plug-Ins/VST3|CLAP|VST`).
  The folder one can write to without a password is highlighted.
- **Rescan plugins** (`POST /api/vst-host/rescan`, admin like `reaper-restart`): REAPER only scans at start, so the
  button restarts it (`routes_system.reaper_restart`), waits until it is back and linked for 3 s, then re-applies the
  draft (a restarted REAPER reopens an empty project). Two taps, the first one says the sound stops; refused during
  a take, a song, a load or in Gig mode (`reamp.busy_reason`). The drawer re-reads the inventory when REAPER answers.

## 7. What proves a platform

- **Tests that only set `sys.platform`** (`monkeypatch.setattr(sys, "platform", "darwin")` and the
  like — about 77 places in `tests/`, e.g. `test_macos_*.py`, `test_desktop_*.py`,
  `test_installer_*.py`) prove the **parsing and branching** of simulated outputs. They do **not**
  prove the platform: no real Core Audio, ASIO, CoreMIDI, permission prompt or REAPER behaviour is
  exercised. A green suite on Linux says nothing about whether golem runs on a Mac.
- **`.github/workflows/desktop-tests.yml`** (manual trigger only, `workflow_dispatch`) runs the full
  test suite on Ubuntu 24.04, Windows Server 2025 and macOS 26, provisions desktop resources, smoke-tests
  a local bridge (`tools/check-desktop-bridge.py`, which fails on any Linux-only value), and renders a
  DI offline through REAPER + NAM VST3 on Windows and macOS (`tools/check-native-nam.py`: NAM alone,
  IR alone, NAM + IR, checked to really change the signal after save and reload). It measures no
  latency or dropouts on a physical interface.
- **`.github/workflows/ci.yml`** runs on every push and pull request (Linux).
- What only real hardware proves: sound-card behaviour, MIDI devices, permission prompts, firewall
  prompts, latency and xruns. Report platform results with the machine, OS version, interface and
  driver.

## 8. macOS — first session on a real Mac

> **Status: PROPOSED (2026-11-29)** — the ordered checklist for the day a Mac is at hand. Everything below was coded
> blind; each step says what to run or click, what to expect, and where to look when it does not happen. Do the steps
> in order: each one relies on the previous. Report results with the Mac model, macOS version, interface and REAPER
> version, then update §3 and §4.

**What to bring.** An Apple-silicon Mac on macOS 14 or later, the Apple Command Line Tools and Python 3.12 or 3.13;
an audio interface with inputs **and** outputs (a Volt, an iTwo); a **second** interface for the card-switch test; one
jack cable; a MIDI foot controller on the interface's DIN port if it has one; a USB MIDI keyboard.

1. **The suite on the real platform.** In the clone: `python3.12 -m venv .venv && .venv/bin/pip install --require-hashes
   -r bridge/requirements.lock && .venv/bin/python -m pytest tests -q`. *Expect* everything green (a few Linux-only
   skips). *If not*: a failure here is a real-platform import or path problem — start with it. The lock now
   installs `sounddevice` on macOS: `.venv/bin/python -c "import sounddevice as sd; print([h['name'] for h in
   sd.query_hostapis()])"` must list `Core Audio` (`bridge/requirements.lock`, `bridge/roundtrip_coreaudio.HOSTAPI`).
2. **The inventory golem reads.** `system_profiler -json SPAudioDataType | python3 -m json.tool | grep -E
   '_name|transport|device_input|device_output'` with the interface plugged. *Expect* the interface with
   `coreaudio_device_transport: coreaudio_device_type_usb` (or `…thunderbolt`) and integer input/output counts, the
   built-in mic as `…builtin`. *If not*: the card list and the start-time switch see nothing — fix
   `desktop_audio._coreaudio_scan` (transport, counts) and `cards.MAC_INTERFACE_TRANSPORTS`.
3. **CoreMIDI names.** `.venv/bin/python -c "import rtmidi; print(rtmidi.MidiIn().get_ports(), rtmidi.MidiOut().get_ports())"`.
   *Expect* the interface's DIN ports to contain its Core Audio name (`Volt 276`, `AudioBox iTwo MIDI In`). *If not*:
   `desktop_midi.mac_card_ports_from` needs another key (the USB id, `desktop_midi._mac_usb_ids`) — note the real names.
4. **Install.** Clone outside Desktop, Documents and Downloads (or let the installer copy it: `tcc_protected`), then
   double-click `install-macos.command`. *Expect* the checks page, an Install screen with five phases
   (`installer/platform_macos.phases`, durations borrowed from Windows), **one** administrator window, Rosetta asked
   before PawPaw. Afterwards: REAPER 7.86 in `/Applications`, NAM 0.8.2 (golem build) with its `/Library/Audio/Plug-Ins/VST3/.golem-nam-version` witness, AVL
   Drumkits, sfizz, Vitalium, and 58 `GoleM FX *.vst3` in `~/Library/Audio/Plug-Ins/VST3` (golem-fx 0.8.4,
   `provision/golem_fx.py`). *If not*: the installer log, `installer/platform_macos.run_elevated`,
   `provision/macos/install-system.sh`, `provision/macos/pins.json`; Gatekeeper quarantine: `xattr -lr` on the bundle.
   Write down the real duration of each phase and put them in `platform_macos.phases`.
5. **Setup's REAPER settings.** In `~/Library/Application Support/REAPER/reaper.ini`: `verchk=0`, the `golem` OSC
   surface, `coreaudioindevnew` / `coreaudiooutdevnew` set to the default devices' **names** (not
   `<default system devices>`), 48000 / 256. *If not*: `provision/desktop.configure_ini`, `coreaudio_default_devices`.
6. **First start** (`golem.app`, or `.venv/bin/python -m provision.desktop start`). *Expect* macOS to ask once for
   Automation (System Events) so REAPER stays hidden; no "REAPER Preferences" or "New version" modal; the boot screen
   goes green in under a minute; Settings ▸ System ▸ Audio Engine lists the Golem Engine as unavailable ("Not on macOS
   yet"). *If not*: `REAPER Preferences` blocking `__startup.lua` shows as "REAPER's golem scripts never started"
   (`monitors._poll_cards`, `scripts_never_started`); logs in `~/Library/Application Support/REAPER/GoleM/logs/bridge.log`
   and `presets/.lua-errors.log`; the hiding in `provision/desktop_window.mac_set_reaper_visible`.
7. **The card as golem sees it.** `curl -s localhost:8770/api/soundcard | python3 -m json.tool`. *Expect* `backend:
   CoreAudio`, `present: true`, the real input/output counts, a latency. *If not*: the telemetry
   (`<runtime>/desktop-audio.json`, written by `golem_desktop_audio.lua`), the empty `MODE` workaround
   (`desktop_audio._with_mode`), `cards.mac_opened_input` (REAPER prefixes `CoreAudio `).
8. **Choose the interface.** Settings ▸ Gear ▸ Soundcard ▸ Configure CoreAudio…: the interface for input **and** output,
   128 samples. *Expect* REAPER to quit politely (Apple Event), restart and confirm; the Soundcard page shows the
   interface; the Dashboard buffer shows 128. *If not*: `desktop_audio._apply_worker` / `_verify_actual`,
   `desktop_window.request_reaper_close`.
9. **Sound.** A factory patch with a reverb, guitar in. *Expect* NAM, cab and the golem-fx reverb to sound; Health
   "Playing is safe". *If not*: `presets/.rig-check.json`, the block's row in `library/catalog/effects-macos.json`
   (golem-fx is applied before it: `golem_rig.lua apply_golem_fx`).
10. **Measure the latency.** Soundcard ▸ **Measure latency…**, a cable from output 1 to input 2, direct monitor off,
    line level. *Expect* "Stop the sound and start" to quit REAPER; **Send a test tone**: macOS may ask for the
    microphone — note **which app** it names; the tone comes back on input 2 at about −12 dBFS; **Measure**: four rows
    (64, 128, 256, 512) with a "Core Audio says" column; **Done** restarts REAPER; the Dashboard then shows the measured round
    trip and "card adds N ms". *If not*: "macOS gave pure silence" = the microphone permission (System Settings ▸
    Privacy & Security ▸ Microphone); "Core Audio device not found" = the PortAudio name differs from the Core Audio
    one (`roundtrip_coreaudio._device`); a refusal on every size = `fail_if_conversion_required` (the device cannot run
    48 kHz, `_settings`); "xrun at frame…" on small sizes = expected below what the Mac holds. Check in Audio MIDI Setup
    whether the device stayed at 48 kHz after the session and whether REAPER reopened it at its own rate. The same
    measurement without the screen, golem stopped: `.venv/bin/python tools/check-roundtrip.py --out 1 --in 2` (plays
    clicks).
11. **The card found at start.** Stop golem, unplug the interface golem uses, plug **only** the second one, start golem.
    *Expect* within ~10 s of REAPER answering: the blue "Sound card changed" banner (old → new), REAPER restarted on the
    new interface, `coreaudioindevnew` rewritten, the log line `cartes : « … » absente, « … » branchée`. Plug the first
    one back: "Use <first>" is offered, nothing switches by itself. Then, during play, unplug the card: the banner says
    it, nothing switches. With **two** other interfaces plugged at start: two "Use …" buttons, no switch. *If not*:
    `monitors._mac_cards`, `_mac_card_absent` (two scans, `here` must not list the configured card),
    `_mac_card_extras`, `desktop_audio.adopt` / `_mac_adopt_request`.
12. **MIDI.** Pick the interface's DIN port as the pedalboard port (Soundcard ▸ MIDI IN). *Expect* the interface's own
    ports **not** listed under USB 1–4; the foot changes scenes. After step 11, `config/midi-ports.json` names the new
    interface's port (`desktop_midi.follow_card`). Unplug and replug the USB keyboard while REAPER runs: *expect*
    "REAPER reopened its MIDI devices" in the hot-plug events (`monitors._poll_hotplug`, `midi_reinit`). *If not*:
    `desktop_midi._mac_card_ports`, REAPER's masks (`desktop_midi.apply_reaper_masks`, `reaper-midihw.ini`).
13. **A REAPER golem left open.** With golem running, end the bridge alone (`ps -axww -o pid=,args= | grep uvicorn`,
    then `kill <pid>`), then start golem again. *Expect* "closing the REAPER golem left open" and a normal start. Check
    that `ps -axww -o pid=,args=` shows REAPER's command line with the `sets/…rpp` project (`open -a … --args` passes
    it). A REAPER you opened yourself on another project must stop the start with "Close REAPER first". *If not*:
    `provision/desktop._golem_reaper_pids`, `_mac_golem_reaper_pids`, `_close_leftover_reaper`.
14. **A new window, a new session.** Close the golem window (golem keeps playing), reopen it from `golem.app`.
    *Expect* the dropouts counter back at 0 (`provision/desktop.session_open` → `/api/system/session-open`). Without
    Chrome or Edge golem opens a browser tab, and the counter is not reset (same on Windows).
15. **Stop and start at login.** ⏻ in the window, then `Stop golem.app`: REAPER quits without a save prompt.
    `python -m provision.desktop autostart on`, log out and in: golem starts (the LaunchAgent has never been loaded).
16. **What stays off on macOS** — check each says so instead of failing: CPU boost (501), System ▸ CPU cores ("cannot
    measure"), REAPER update from the app ("not available on macOS yet"), network changes (501), the Golem Engine.
17. **Added by the 2026-12-25 audit** (each one is coded blind):
    - **No Rosetta:** on Apple silicon, check `/usr/bin/arch -x86_64 /usr/bin/true` fails before installing. *Expect*
      sfizz and Vitalium installed from their package payloads (`install-system.sh pkg_payloads`), no Rosetta prompt.
    - **A protected folder:** on the Folder screen, type `~/Documents/golem`. *Expect* a refusal on screen.
    - **A downloaded zip:** Gatekeeper on `install-macos.command` ("Open Anyway"), then the one administrator window.
    - **Which app each prompt names** (Terminal, golem, Python, REAPER) for Microphone, Automation ▸ System Events,
      Automation ▸ REAPER (at the first quit) and Local Network, from the Terminal, from `golem.app` and from the login
      agent.
    - **REAPER's microphone prompt at the first start:** is the guitar silent before the consent, and does it come back
      without restarting REAPER?
    - **REAPER stays hidden** through the whole start, evaluation nag included (`desktop.start_reaper_window_guard`).
    - **Restart REAPER with a modal open** (leave "REAPER Preferences" open): *expect* REAPER terminated and reopened
      (`desktop_window._mac_force_close`), not "could not be closed".
    - **DIN default:** with `config/midi-ports.json` absent, the foot works on the interface's DIN port
      (`desktop_midi.card_default`).
    - **Unplug the card during play**, replug: *expect* the recovery to wait for the card instead of "check the cable".
    - `codesign -dv` and `xattr -l` on `/Library/Audio/Plug-Ins/VST3/NeuralAmpModeler.vst3`; the LV2 plugins (avldrums,
      sfizz, vitalium) in REAPER's plugin list; REAPER's errors in `/tmp/golem-reaper.log`.
    - **ffmpeg:** `native/ffmpeg/bin/ffmpeg -version` runs natively (`file` says arm64 on Apple silicon) and Gatekeeper
      does not block it; a take uploads, a preview renders. Without it, a take shows `no_ffmpeg`.
    - **An in-app update** (Settings ▸ About): `ls -l install-macos.command` keeps its `x`.

When a step passes, turn its ⚠ in §3 into ✅ with the date; when it fails, the fix and its test go in the same commit
as the line of this checklist that found it.

