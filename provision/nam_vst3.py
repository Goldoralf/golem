# SPDX-License-Identifier: GPL-3.0-or-later
"""LE RATTRAPAGE DU NAM VST3 SOUS WINDOWS (docs/update.md §3 bis, 2026-12-10).

Le NAM bâti par golem (pins.json `nam_golem`) se pose par l'étape ÉLEVÉE de l'installateur
(provision/windows/install-system.ps1 -Nam) : `setup` et la mise à jour depuis Settings ▸ About ne la jouaient pas, et un
rack installé gardait son 0.7.15 sous un code qui épingle 0.8.1. Ici : la même étape, UNE invite Windows (UAC), quand
le NAM présent est un NAM que cette étape remplacerait — le 0.7.13 officiel ou un build golem plus ancien, reconnus à
leur empreinte, comme le fait le script. Un NAM posé par quelqu'un d'autre n'est jamais touché, ni demandé."""
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "provision" / "windows" / "install-system.ps1"


def pin(pins_path=None):
    with open(pins_path or ROOT / "provision" / "windows" / "pins.json", encoding="utf-8") as f:
        return json.load(f).get("nam_golem") or {}


def bundle(common=None):
    common = common or os.environ.get("CommonProgramFiles", r"C:\Program Files\Common Files")
    return Path(common) / "VST3" / "NeuralAmpModeler.vst3"


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def needed(common=None, pins_path=None, platform=None):
    """Vrai quand install-system.ps1 -Nam REMPLACERAIT la DLL : témoin différent de l'épingle ET DLL reconnue (le
    0.7.13 officiel, ou un build golem de `upgrades_sha256`). Jamais hors Windows, jamais sans NAM installé (la ligne
    d'installation le pose), jamais un NAM inconnu. GOLEM_NAM_CATCH_UP=0 le coupe."""
    if (platform or sys.platform) != "win32" or os.environ.get("GOLEM_NAM_CATCH_UP", "1") == "0":
        return False
    p = pin(pins_path)
    if not p.get("version"):
        return False
    vst = bundle(common)
    dll = vst / "Contents" / "x86_64-win" / "NeuralAmpModeler.vst3"
    if not dll.is_file():
        return False
    mark = vst / "golem-nam-version.txt"
    have = mark.read_text(encoding="utf-8-sig", errors="replace").strip() if mark.is_file() else ""
    if have == p["version"]:
        return False
    sha = _sha256(dll)
    return sha == p.get("replaces_sha256") or sha in (p.get("upgrades_sha256") or [])


def _elevate_win():
    # chargé par son chemin, comme le désinstallateur : installer/ n'est pas un paquet du dépôt
    spec = importlib.util.spec_from_file_location("golem_elevate_win", ROOT / "installer" / "elevate_win.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def upgrade(emit=print):
    """L'étape élevée -Nam, son journal relayé à emit. Rend son code (0 = posé, 1223 = invite refusée). REAPER et le
    Golem Engine doivent être arrêtés : une DLL chargée ne se remplace pas."""
    ew = _elevate_win()
    fd, logf = tempfile.mkstemp(suffix=".log", prefix="golem-install-nam-")
    os.close(fd)
    args = ["-Log", logf, "-Nam"]
    R = None
    try:
        from provision import receipt as R
        rcpt = R.receipt_path()
        if rcpt:
            args += ["-Receipt", str(rcpt)]
    except Exception:
        R = None
    emit("→ NeuralAmpModeler: Windows asks your permission once (UAC) — approve it to update the amp engine")
    try:
        rc = ew.run(str(SCRIPT), args, logf, lambda ln: emit(ln.rstrip()),
                    lambda argv: subprocess.call(argv, creationflags=ew.NO_WINDOW))
    finally:
        if R is not None:
            try:
                R.merge_pending()
            except Exception:
                pass
        try:
            os.unlink(logf)
        except OSError:
            pass
    if rc == ew.DENIED:
        emit("⚠ NeuralAmpModeler not updated: the Windows permission was not granted — asked again at the next update")
    return rc
