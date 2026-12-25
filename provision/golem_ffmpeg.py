# SPDX-License-Identifier: GPL-3.0-or-later
"""ffmpeg pour golem sous Windows et macOS — posé par l'installation dans <ROOT>/native/ffmpeg/bin.

Pourquoi (audit 2026-12-25) : sous Linux, install.sh pose ffmpeg par apt ; sous Windows et macOS, RIEN ne le posait.
Sans lui, aucune prise ne monte vers golem.fm, ni démo, ni rendu de groove, ni séparation (bridge/config.py
has_ffmpeg, `caps.ffmpeg` au battement). bridge/config.py cherche D'ABORD dans FFMPEG_LOCAL_DIR = <ROOT>/native/
ffmpeg/bin : c'est là qu'on pose, sans droits d'administrateur et sans toucher au PATH.

Les archives sont des COPIES ÉPINGLÉES dans Goldoralf/golem-binaries (release `ffmpeg-<VERSION>`), refaites à partir
de builds publics dont l'empreinte amont a été vérifiée :
  · Windows x86_64 : BtbN/FFmpeg-Builds, build LGPL « shared » (ffmpeg.exe, ffprobe.exe et leurs DLL ; ffplay retiré) ;
  · macOS arm64 et x86_64 : ffmpeg.martin-riedl.de, builds « release » statiques (GPL), un binaire par processeur.
Ce qu'il faut à golem dedans : libmp3lame, opus, flac, pcm, et les filtres loudnorm, ebur128, amix, alimiter.
La source (ffmpeg-<VERSION>.tar.xz) et SOURCES.md (builds, commits de leurs scripts, licences) sont dans la même release.
Les empreintes vivent dans provision/windows/pins.json et provision/macos/pins.json, clé `ffmpeg`.

Une mise à jour depuis Settings ▸ About ne retire pas native/ffmpeg (il n'est pas dans le manifeste du code) ;
needed() dit s'il faut (re)poser : absent, ou d'une autre VERSION. Jamais fatal : sans ffmpeg, la prise attend sur le
rack (uploader « no_ffmpeg ») et golem.fm n'envoie plus les jobs qui en ont besoin.

    python provision/golem_ffmpeg.py            # Windows / macOS : télécharge, vérifie, pose
    python provision/golem_ffmpeg.py --check    # dit ce qui est posé, sans rien télécharger
"""
import hashlib
import io
import json
import os
import platform as _platform
import shutil
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
VERSION = "9.1"
STAMP_NAME = "VERSION"
TOOLS = ("ffmpeg", "ffprobe")


def _os(platform=None):
    p = platform or sys.platform
    return p if p in ("win32", "darwin") else "linux"


def _arch(machine=None):
    m = (machine or _platform.machine() or "").lower()
    return "arm64" if m in ("arm64", "aarch64") else "x86_64"


def home(root=None):
    """<ROOT>/native/ffmpeg — le dossier posé ; bin/ dedans est FFMPEG_LOCAL_DIR de bridge/config.py."""
    return Path(root or ROOT) / "native" / "ffmpeg"


def pin(platform=None, machine=None):
    """{url, sha256} de l'archive de CE système et de CE processeur, lus dans pins.json."""
    o = _os(platform)
    if o == "linux":
        raise RuntimeError("ffmpeg: on Linux, provision/install.sh installs it with apt")
    pins = json.loads((HERE / ("windows" if o == "win32" else "macos") / "pins.json").read_text(encoding="utf-8"))
    p = (pins.get("ffmpeg") or {}).get(_arch(machine)) or {}
    if not (p.get("url") and p.get("sha256")):
        raise RuntimeError(f"ffmpeg: no pinned archive for {o} {_arch(machine)} in pins.json")
    return {"url": p["url"], "sha256": p["sha256"]}


def _members(data, name):
    """[(nom de fichier, lecteur d'octets)] des fichiers de bin/ dans l'archive, à plat. Refuse un chemin qui sort de
    la racine et un lien ; ignore le reste (LICENSE, doc)."""
    rows = []
    if name.endswith(".zip"):
        z = zipfile.ZipFile(io.BytesIO(data))
        entries = [(i.filename, i.is_dir(), (lambda i=i: z.read(i))) for i in z.infolist()]
    else:
        t = tarfile.open(fileobj=io.BytesIO(data), mode="r:*")
        entries = []
        for m in t.getmembers():
            if not (m.isdir() or m.isfile()):
                raise RuntimeError(f"ffmpeg: unexpected entry {m.name} (link or device)")
            entries.append((m.name, m.isdir(), (lambda m=m: t.extractfile(m).read())))
    for raw, is_dir, read in entries:
        parts = [p for p in raw.replace("\\", "/").split("/") if p and p != "."]
        if raw.startswith("/") or ".." in parts or (parts and ":" in parts[0]):
            raise RuntimeError(f"ffmpeg: unsafe path {raw}")
        if is_dir or len(parts) < 2 or parts[-2] != "bin":
            continue
        rows.append((parts[-1], read))
    return rows


def place(data, name, root=None, log=print):
    """Pose bin/ de l'archive (octets DÉJÀ vérifiés) dans <root>/native/ffmpeg/bin, à côté puis renommé : un bridge
    qui cherche ffmpeg ne voit jamais un dossier à moitié copié. Rend le dossier bin posé."""
    rows = _members(data, name)
    names = {n.lower() for n, _ in rows}
    exe = ".exe" if name.endswith(".zip") else ""
    missing = [t for t in TOOLS if (t + exe) not in names]
    if missing:
        raise RuntimeError(f"ffmpeg: {', '.join(missing)} missing from the archive")
    h = home(root)
    h.mkdir(parents=True, exist_ok=True)
    tmp = h / "bin.part"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    for n, read in rows:
        out = tmp / n
        out.write_bytes(read())
        if os.name != "nt":
            os.chmod(out, 0o755)
    final = h / "bin"
    if final.exists():
        shutil.rmtree(final)
    os.replace(tmp, final)
    (h / STAMP_NAME).write_text(VERSION + "\n", encoding="utf-8")
    log(f"✓ ffmpeg {VERSION} → {final}")
    return final


def installed_version(root=None):
    try:
        return (home(root) / STAMP_NAME).read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def found(root=None, platform=None):
    exe = ".exe" if _os(platform) == "win32" else ""
    b = home(root) / "bin"
    return all((b / (t + exe)).is_file() for t in TOOLS)


def needed(root=None, platform=None):
    """À poser : Windows/macOS, et ffmpeg absent de native/ffmpeg ou d'une autre version que celle épinglée ici."""
    if _os(platform) == "linux":
        return False
    return not (found(root, platform) and installed_version(root) == VERSION)


def install(fetch=None, log=print, root=None, platform=None, machine=None, timeout=300):
    """Télécharge l'archive épinglée, vérifie son empreinte, pose bin/. `fetch(url) -> bytes` remplaçable (tests)."""
    p = pin(platform, machine)
    if fetch is None:
        def fetch(url):
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (golem install)"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
    name = p["url"].rsplit("/", 1)[-1]
    log(f"→ downloading {name} (ffmpeg {VERSION})")
    data = fetch(p["url"])
    got = hashlib.sha256(data).hexdigest()
    if got != p["sha256"]:
        raise RuntimeError(f"ffmpeg archive changed upstream (sha256 {got[:12]}…, pinned {p['sha256'][:12]}…) "
                           "— not installed")
    return place(data, name, root, log=log)


def main(argv):
    if "--check" in argv:
        ok = found()
        print(f"{'✓' if ok else '✗'} ffmpeg {installed_version() or '—'} in {home() / 'bin'}")
        return 0 if ok else 1
    if "--needed" in argv:
        return 0 if needed() else 1
    install()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as e:
        print(f"✗ {e}", file=sys.stderr)
        sys.exit(1)
