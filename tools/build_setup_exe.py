#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""golem-setup.exe — le fichier Windows à double-cliquer, construit depuis un TAG (docs/installer.md §1 bis, 2026-12-01).

    tools/build_setup_exe.py v0.7.6 --out DIR            # DIR/golem-setup.exe (le bootstrap.ps1 DE CE TAG, embarqué)
    tools/build_setup_exe.py v0.7.6 --out DIR --sign ~/.ssh/golem_release.pub   # + golem-setup.exe.sig
    tools/build_setup_exe.py v0.7.5 --upload --sign KEY  # l'ajoute à une release DÉJÀ publiée (gh release upload)
    tools/build_setup_exe.py HEAD --out DIR              # construction de contrôle (CI) : pas de release épinglée

Compilé ici, sous Linux, par le compilateur croisé MinGW-w64 (`sudo apt install gcc-mingw-w64-x86-64`) : pas besoin
d'un Windows pour publier. La construction est REPRODUCTIBLE (pas d'horodatage dans l'en-tête PE, chemins de build
fixes) : deux constructions du même tag donnent les mêmes octets, ce que la CI et tests/test_build_setup_exe.py vérifient.

NON SIGNÉ Authenticode (décision du mainteneur, 2026-12-01) : SmartScreen avertit. `--sign` pose à côté une signature
SSH de la clé de release (`ssh-keygen -Y sign -n git`, comme SHA256SUMS) : qui veut vérifier le peut —
    ssh-keygen -Y verify -f provision/release-signers -I golem -n git -s golem-setup.exe.sig < golem-setup.exe
"""
import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "installer" / "windows-setup"
NAME = "golem-setup.exe"
REPO = os.environ.get("GOLEM_REPO_SLUG", "Goldoralf/golem")
CC = "x86_64-w64-mingw32-gcc"
WINDRES = "x86_64-w64-mingw32-windres"
TAG_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
HINT = "the MinGW-w64 cross-compiler is missing: sudo apt install gcc-mingw-w64-x86-64"


def die(msg):
    print("✗ " + msg, file=sys.stderr)
    sys.exit(1)


def bootstrap_at(ref):
    """Les octets de provision/bootstrap.ps1 AU ref demandé — jamais l'arbre de travail : le fichier publié doit lancer
    ce que le tag signé contient."""
    r = subprocess.run(["git", "-C", str(ROOT), "show", f"{ref}:provision/bootstrap.ps1"], capture_output=True)
    if r.returncode != 0:
        die(f"provision/bootstrap.ps1 not found at {ref}: {r.stderr.decode(errors='replace').strip()}")
    return r.stdout


def header(tag, script):
    """bootstrap_ps1.h : le tag, le script en octets, son empreinte. Rien qui dépende de la machine ou de l'heure."""
    rows = [", ".join(f"0x{b:02x}" for b in script[i:i + 20]) for i in range(0, len(script), 20)]
    return ("// généré par tools/build_setup_exe.py — ne pas éditer\n"
            f"#define GOLEM_TAG L\"{tag}\"\n"
            f"#define BOOTSTRAP_SHA256 \"{hashlib.sha256(script).hexdigest()}\"\n"
            f"#define BOOTSTRAP_LEN {len(script)}u\n"
            "static const unsigned char BOOTSTRAP[] = {\n  " + ",\n  ".join(rows) + "\n};\n")


def version_of(tag):
    m = TAG_RE.match(tag)
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)


def build(ref, out_dir):
    """Construit out_dir/golem-setup.exe ; rend son chemin."""
    for tool in (CC, WINDRES):
        if not shutil.which(tool):
            die(HINT)
    tag = ref if TAG_RE.match(ref) else ""               # HEAD, une branche : construction de contrôle, rien d'épinglé
    script = bootstrap_at(ref)
    major, minor, patch = version_of(tag)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    # un dossier de build au NOM FIXE : le chemin des sources finit dans les messages du compilateur, jamais dans le
    # binaire avec -s, mais on ne parie pas — reproductible = mêmes entrées, au même endroit
    work = Path(tempfile.gettempdir()) / "golem-setup-build"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir()
    try:
        for f in ("setup.c", "setup.rc", "setup.manifest"):
            shutil.copy(SRC / f, work / f)
        (work / "bootstrap_ps1.h").write_text(header(tag, script), encoding="utf-8")
        ver = f"{major}.{minor}.{patch}.0"
        defs = [f"-DGOLEM_VER_MAJOR={major}", f"-DGOLEM_VER_MINOR={minor}", f"-DGOLEM_VER_PATCH={patch}",
                f'-DGOLEM_VER_STR=\\"{ver}\\"']
        env = {**os.environ, "SOURCE_DATE_EPOCH": "0", "LC_ALL": "C"}
        run = lambda *a: subprocess.run(list(a), cwd=work, env=env, check=True)  # noqa: E731
        run(WINDRES, *defs, "-O", "coff", "-i", "setup.rc", "-o", "setup.res.o")
        run(CC, "-Os", "-s", "-municode", "-Wall", "-Werror", "-static", "-ffile-prefix-map=%s=." % work,
            "-o", NAME, "setup.c", "setup.res.o", "-Wl,--no-insert-timestamp", "-Wl,--build-id=none")
        dest = out_dir / NAME
        shutil.copy(work / NAME, dest)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return dest


def sign(path, key):
    sig = Path(str(path) + ".sig")
    if sig.exists():
        sig.unlink()
    r = subprocess.run(["ssh-keygen", "-Y", "sign", "-f", str(key), "-n", "git", str(path)], capture_output=True)
    if r.returncode != 0:
        die("signing failed: " + r.stderr.decode(errors="replace").strip())
    with open(path, "rb") as f:
        v = subprocess.run(["ssh-keygen", "-Y", "verify", "-f", str(ROOT / "provision" / "release-signers"), "-I", "golem",
                            "-n", "git", "-s", str(sig)], stdin=f, capture_output=True)
    if v.returncode != 0:
        die("the signature does not verify against provision/release-signers")
    return sig


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("ref", help="a release tag (vX.Y.Z), or HEAD for a check build")
    ap.add_argument("--out", help="where to write golem-setup.exe (default: a temporary folder)")
    ap.add_argument("--sign", metavar="KEY", help="sign with the release key (its .pub, the agent holds the private key)")
    ap.add_argument("--upload", action="store_true", help="attach to the already published release of this tag")
    a = ap.parse_args()
    if a.upload and not TAG_RE.match(a.ref):
        die("--upload needs a release tag (vX.Y.Z)")
    if a.upload and not a.sign:
        die("--upload needs --sign: a published file always comes with its signature")
    out = Path(a.out) if a.out else Path(tempfile.mkdtemp(prefix="golem-setup-"))
    exe = build(a.ref, out)
    files = [exe]
    if a.sign:
        files.append(sign(exe, a.sign))
    print(f"✓ {exe} ({exe.stat().st_size} bytes, sha256 {hashlib.sha256(exe.read_bytes()).hexdigest()})")
    if a.upload:
        subprocess.run(["gh", "release", "upload", a.ref, "-R", REPO, "--clobber", *map(str, files)], check=True)
        print(f"✓ attached to release {a.ref}: https://github.com/{REPO}/releases/download/{a.ref}/{NAME}")


if __name__ == "__main__":
    main()
