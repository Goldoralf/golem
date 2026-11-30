# Windows test of the separation program install — handoff note (2026-11-30)

> **Status: TO RUN** — written on the Linux dev box for the agent session that opens on the Windows dev box (golem_3,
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

_(to be filled in by the Windows session)_
