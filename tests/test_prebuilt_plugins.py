# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugins Linux précompilés (provision/fetch-prebuilt.sh, dépôt public Goldoralf/golem-binaries, 2026-10-23)."""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROV = os.path.join(ROOT, "provision")


def _read(name):
    return open(os.path.join(PROV, name), encoding="utf-8").read()


def test_chaque_archive_precompilee_demandee_est_epinglee():
    base = re.search(r'GOLEM_PREBUILT_BASE:-([^}]+)\}', _read("fetch-prebuilt.sh")).group(1)
    pinned = {ln.split()[1] for ln in _read("downloads.sha256").splitlines() if ln and not ln.startswith("#")}
    assets = set()
    for script in ("install-zconvo.sh", "install-nam.sh", "install-spectral.sh"):
        assets |= set(re.findall(r"\b(?:prebuilt|pre) ([A-Za-z_.-]+\.(?:lv2|vst3|clap)) ", _read(script)))
    # GoleM Freeze n'est plus posé depuis le 2026-11-15 ; Prisma et Spectral Compressor depuis le 2026-11-27
    assert len(assets) == 4
    for a in assets:
        assert f"{base}/{a}.tar.gz" in pinned, a


def test_les_binaires_viennent_du_depot_public():
    # un dépôt PRIVÉ répond 404 à un installateur non connecté à GitHub : sfizz et NAM l'ont montré
    sums = _read("downloads.sha256") + _read("windows/pins.json") + _read("macos/pins.json")
    assert "Goldoralf/golem/releases/download" not in sums


def test_freeze_n_est_plus_pose():
    # le bloc freeze est retiré (catalogue v48) : ni précompilé ni compilé ; Spectral Compressor et Rust non plus
    # depuis le 2026-11-27 (gfx-spectralcomp) — seul PaulXStretch reste
    sh = "\n".join(ln for ln in _read("install-spectral.sh").splitlines() if not ln.lstrip().startswith("#"))
    assert "Freeze" not in sh and "golem_freeze" not in sh and "FREEZE" not in sh
    assert "spectral_compressor" not in sh and "Spectral-Compressor" not in sh and "rustup" not in sh and "cargo" not in sh
    assert "PaulXStretch.vst3" in sh
    assert not os.path.exists(os.path.join(PROV, "install-prisma.sh"))
    assert "GoleM-Freeze" not in _read("downloads.sha256")
    assert not os.path.exists(os.path.join(ROOT, "plugins", "golem_freeze"))


def test_un_nam_compile_ici_d_une_autre_version_est_recompile():
    # 2026-12-07 (v0.2.2 → v0.2.3) : la marque « compilé ici » porte le commit — sans ça, un processeur sans x86-64-v3
    # gardait pour toujours le NAM compilé à sa première installation
    sh = _read("install-nam.sh")
    commit = re.search(r'^NAM_COMMIT="([0-9a-f]{40})"', sh, re.M).group(1)
    assert "printf '%s' '$NAM_COMMIT' > '$BUILT_HERE'" in sh and "touch '$BUILT_HERE'" not in sh
    assert '[ "$(cat "$BUILT_HERE" 2>/dev/null)" = "$NAM_COMMIT" ]' in sh
    # le précompilé (golem-binaries) et la release de plugins.sh sont la même version que ce commit
    ver = re.search(r'^NAM_VER="(v[0-9.]+)"', _read("plugins.sh"), re.M).group(1)
    assert re.search(rf'# tag {re.escape(ver)} ', sh) and commit


def test_le_convolveur_porte_notre_correctif():
    # l'amont seul (05405cb) détruit encore le baffle qu'il vient de charger (2027-01-01) : le patch doit rester
    # appliqué, et un précompilé qui ne le porte pas doit être refusé (sa marque diffère)
    sh = _read("install-zconvo.sh")
    assert "git apply '$ZC_PATCH'" in sh
    assert 'ZC_STAMP="x42/zconvo.lv2 $ZC_COMMIT + zconvo-retired-engines.patch"' in sh
    patch = _read(os.path.join("patches", "zconvo-retired-engines.patch"))
    assert "clv_retired" in patch and "diff --git a/src/lv2.cc b/src/lv2.cc" in patch
