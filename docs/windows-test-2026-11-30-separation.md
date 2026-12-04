# Windows test of the separation program install — handoff note (2026-11-30)

> **Status: RUN 2026-12-04 on the Windows dev box (results at the end) — three bugs found and FIXED the same day.** Was: written on the Linux dev box for the agent session that opens on the Windows dev box (golem_3,
> the same PC in dual boot). The agent runs the checks below with the user, **fills in the "Results" section at the end
> of this file** (and nothing else, unless a fix is needed — then say which commit), and the Linux session reads it
> back. Delete this file once its conclusion is copied into `docs/separation.md` §4.3.

## What to test

[separation.md](separation.md) §4.3, CODED 2026-11-30 (`bridge/separation_install.py`, `app/separation-models.js`,
recipe `config/separation-programs/audio-separator.json`). In Settings ▸ Engines ▸ Separation ▸ **+ Add engine** ▸
*A program on this machine*:

- step **Program**: golem installs audio-separator itself, in a venv of the bridge's base Python under
  `assets\separation\programs\audio-separator\venv`; two variants — *With the NVIDIA graphics card* (only when
  `nvidia-smi -L` answers; PyTorch from `https://download.pytorch.org/whl/cu128`, **chosen blind**) and *On the
  processor* (PyTorch from the CPU index);
- step **Command** ▸ **Program's list…**: the program's own catalogue (`--list_models --list_format json`), Install per
  line (the program's `--download_model_only`), then **Use** fills Model and the models folder.

Proven on Linux only (CPU variant: install 1.6 GB, 169 models listed, one downloaded, *Try it* = 2 stems in 12 s).
**Never run on Windows.**

## Before you start

1. `git pull` on golem main, then restart golem (the bridge must run the new code).
2. Nobody plays: the install is refused while golem is busy, and it downloads several GB.
3. Free disk space: about 8 GB for the NVIDIA variant, 3 GB for the CPU one.

## The checks

1. **Install, NVIDIA variant** (if the PC has an NVIDIA card; otherwise the CPU one). Watch the progress line. Note the
   time, the size of `assets\separation\programs\audio-separator\venv`, and whether it ends on *installed by golem*.
   - Likely Windows traps to watch: **path length** (PyTorch has deep paths — if pip fails with a path error, note
     the full golem folder path and whether long paths are enabled); **Defender** slowing or locking files; the
     **cu128** index not matching the PyTorch version pip picks (then the venv holds a CPU PyTorch: check with
     `venv\Scripts\python -c "import torch; print(torch.__version__, torch.cuda.is_available())"`).
   - On failure: the last 40 lines of `presets\.separation\install.log`.
2. **Cancel**: start an install again (`POST /api/separation/program-install` with `{"id":"audio-separator"}` or
   from the screen after removing the folder), press Cancel during the download. Expected: the job says cancelled,
   no python/pip process left (Task Manager), no `complete` file. Then install again for real.
3. **The list**: Program's list… shows the program's groups (four on Linux) and about 169 models; the search filters.
4. **One model**: Install a small one (a few tens of MB), then Use, then *Try it* on the excerpt: stems appear, and with the
   NVIDIA variant it should be clearly faster than real time. Then finish the stepper (Name, the box, Test) and note
   the measured real-time factor. Remove the test engine and the model afterwards (Remove on the line).
5. **Detection**: if an audio-separator was already installed by hand, both copies are listed in step Program
   (*installed by golem* first, *found on this golem*).
6. **Render**: the Program step during an install, and the model list, at 1024×600 with no page scroll.

## Also to look at (from the Linux session)

- The nightly CI of 29/11 failed on two Windows-only tests, fixed in `303648f9` (`bridge/outstage.py` cache key,
  `tests/test_cpu_tuning.py` skip). If the night run of 30/11 is red again on `windows-2025`, run
  `pytest tests/test_outstage.py tests/test_cpu_tuning.py` here and report.

## Results

Run on 2026-12-04 on the Windows dev box (golem_3, Windows 11 Home 26300, RTX 4070 Laptop, driver 610.62 = CUDA 13.3,
long paths **enabled** — so the path-length trap could not show here), golem `main` after `cd90ceb3`, bridge restarted.
Driven through the API and the real screen (headless Chrome, 1024×600). Test excerpt: 40 s mixed from local backing
stems, removed afterwards with the test engine and the model; the program itself is left installed (3.9 GB).

Three bugs, fixed in the same commit as these results:

- **The NVIDIA variant installed a CPU PyTorch, silently.** With `extra_index: cu128`, pip downloaded
  `torch-2.15.0-cp312-cp312-win_amd64.whl` (126.7 MB, PyPI): the cu128 index stops at 2.11, PyPI is at 2.15, pip takes
  the highest version across indexes. The install ended "installed by golem" on the processor. Fix: the variant's
  `first: {pip: [torch, torchvision], index: {windows: …/cu132}}` installs torch **from the CUDA index alone** before the
  package (pip then keeps it), and `verify` checks `torch.cuda.is_available()` in the venv — a variant that does not
  keep its promise now fails with a message instead ([separation.md](separation.md) §4.3). cu132 is today's newest
  CUDA index carrying 2.15 for Windows; when it lags, `verify` says so.
- **Cancel did nothing while pip was silent.** `_run` read the output with a blocking `read1`: Cancel (and the
  timeout) were only seen at pip's next line — minutes during a big download with `--progress-bar off` or during
  "Installing collected packages". Seen: Cancel pressed during the torch download, the install ran to its end, *then*
  cancelled and removed the venv. Fix: the output is read in its own thread; test `test_cancel_arrete_un_processus_muet`
  (fails on the old code: 62 s instead of < 1 s).
- **The stepper could not get past "Try it"** for a program or an ONNX file: the Name step read `license` (undefined;
  the state is `licence`) — `ReferenceError` in the console, Next did nothing. In the code since v0.6; on Linux the run
  stopped at *Try it*. Fix: `app/separation-add.js`.

The checks, after the fixes:

1. **Install, NVIDIA variant** ✓ — 8 min 45 (08:16:34 → 08:25:19), `torch-2.15.0+cu132` (2108 MB) then
   audio-separator 0.49.1 from PyPI, torch kept; venv **3.9 GB**; ends on *installed by golem* (`managed: true`).
   In the venv: `torch 2.15.0+cu132`, `cuda.is_available() True` (RTX 4070), onnxruntime-gpu 1.32 with
   `CUDAExecutionProvider`. No Defender trouble seen.
2. **Cancel** ✓ (after the fix) — pressed during the silent torch download: `cancelled` in 2 s, no python/pip left,
   venv and `complete` removed.
3. **The list** ✓ — 169 models in 4.6 s, groups MDXC 97 · MDX 39 · VR 29 · Demucs 4; search ("karaoke") and the
   group/Installed chips filter.
4. **One model** ✓ — `UVR-MDX-NET-Inst_HQ_3.onnx` (66.8 MB) installed in 16 s; Use fills Model and the models folder;
   *Try it*: 2 files in 11.5 s, guessed Instrumental → other, Vocals → vocals; the log shows CUDA for torch and
   onnxruntime. Name ▸ Add and test: **passed, 0.70× real time**, residual −24 dB, silence stays silent. The 0.70× is
   mostly the program's start (~8 s of torch import and model load per run), not the separation. Engine, model and
   excerpt removed afterwards.
5. **Detection** — only the golem copy here (no hand-installed audio-separator on this PC): listed *installed by
   golem*. The two-copies case is not tested.
6. **Render** ✓ — Program step during the install, the model list, Try it, Name and Test at 1024×600: no page scroll,
   the list scrolls inside the card, no console error after the fix. Nits: the progress line shows pip's URL-encoded
   name (`torch-2.15.0%2Bcu132…`); the program field's placeholder is a Unix path (`/path/to/separate-tool`) on Windows.

Also: `pytest tests/test_outstage.py tests/test_cpu_tuning.py` pass here.
