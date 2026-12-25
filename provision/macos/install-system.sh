#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# GoleM — ce qui s'installe en ADMINISTRATEUR sous macOS (docs/platforms.md, 2026-10-04).
# Le pendant de provision/windows/install-system.ps1 : lancé UNE fois par installer/platform_macos.py
# derrière la fenêtre d'administrateur de macOS (osascript « with administrator privileges »).
#
#   install-system.sh --log FICHIER [--reaper] [--nam] [--avldrums] [--sfizz] [--vitalium]
#
# Chaque fichier vient de provision/macos/pins.json (adresse ET empreinte) : une empreinte qui ne
# correspond pas ARRÊTE l'étape, on ne pose pas un binaire que personne n'a vérifié. Écrit SANS Mac :
# la recette (docs/private/recette-macos.md §1) est la première fois qu'il tourne.
# Le journal est en anglais : l'installateur l'affiche tel quel (CLAUDE.md, règle 4).
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
PINS="$HERE/pins.json"
LOG=/dev/stdout
DO_REAPER=0; DO_NAM=0; DO_AVL=0; DO_SFIZZ=0; DO_VITALIUM=0
while [ $# -gt 0 ]; do
  case "$1" in
    --log) LOG="$2"; shift ;;
    --reaper) DO_REAPER=1 ;;
    --nam) DO_NAM=1 ;;
    --avldrums) DO_AVL=1 ;;
    --sfizz) DO_SFIZZ=1 ;;
    --vitalium) DO_VITALIUM=1 ;;
    *) echo "unknown option $1" >>"$LOG"; exit 2 ;;
  esac
  shift
done
exec >>"$LOG" 2>&1

# sur la sortie d'ERREUR (= le journal) : fetch rend son chemin sur la sortie standard, capturée par $(…)
say() { printf '▶ %s\n' "$*" >&2; }
ok() { printf '✓ %s\n' "$*" >&2; }
fail() { printf '✗ %s\n' "$*" >&2; exit 1; }
warn() { printf '⚠ %s\n' "$*" >&2; }
# plutil lit le JSON depuis macOS 12 : aucun Python (celui de /usr/bin n'est qu'un stub sans Xcode)
pin() { /usr/bin/plutil -extract "$1" raw -o - "$PINS" 2>/dev/null; }

DL="/Library/Caches/GoleM/installers"
mkdir -p "$DL"

fetch() {   # fetch <clé de pins.json> -> chemin du fichier vérifié
  local key="$1" url sha file got
  url="$(pin "$key.url")"; sha="$(pin "$key.sha256")"
  [ -n "$url" ] && [ -n "$sha" ] || fail "$key: no pinned URL or checksum in pins.json"
  file="$DL/$(basename "$url")"
  if [ ! -f "$file" ] || [ "$(shasum -a 256 "$file" | cut -d' ' -f1)" != "$sha" ]; then
    say "downloading $(basename "$url")"
    curl -fL --retry 3 --silent --show-error "$url" -o "$file.part" || fail "$key: download failed ($url)"
    mv -f "$file.part" "$file"
  fi
  got="$(shasum -a 256 "$file" | cut -d' ' -f1)"
  [ "$got" = "$sha" ] || fail "$key: checksum mismatch (got ${got:0:12}…, pinned ${sha:0:12}…) — not installed"
  echo "$file"
}

mount_dmg() {  # mount_dmg <dmg> <point> — l'image de REAPER porte une licence (SLA)
  mkdir -p "$2"
  # sans terminal, hdiutil affiche la licence par un PAGER puis attend « Y » : PAGER=cat la vide d'un coup, `yes` répond
  # à chaque question ; -noverify : l'empreinte est déjà vérifiée par fetch. `yes` meurt de SIGPIPE à la fin (pipefail) :
  # on juge sur la présence du point de montage, pas sur le code du tube.
  yes | PAGER=cat hdiutil attach "$1" -nobrowse -noautoopen -noverify -mountpoint "$2" >/dev/null
  [ -n "$(ls -A "$2" 2>/dev/null)" ] || fail "cannot open $(basename "$1")"
}

unmount_dmg() { hdiutil detach "$1" -quiet >/dev/null 2>&1 || hdiutil detach "$1" -force -quiet >/dev/null 2>&1 || true; }

install_pkg() {  # install_pkg <pkg> <nom>
  installer -pkg "$1" -target / || fail "$2: the package did not install"
}

# Rosetta : 0 si un paquet qui déclare hostArchitectures=x86_64 peut passer (`installer` le refuse sans elle sur Apple
# silicon). Rien à faire sur un Mac Intel ; licence acceptée en ligne de commande (la même que celle de macOS).
ensure_rosetta() {
  [ "$(uname -m)" = arm64 ] || return 0
  /usr/bin/arch -x86_64 /usr/bin/true 2>/dev/null && return 0
  say "Rosetta (an x86_64-only package asks for it)"
  softwareupdate --install-rosetta --agree-to-license >/dev/null 2>&1
}

# pkg_payloads <pkg> <nom> — les charges utiles d'un paquet SANS `installer`, donc sans sa garde d'architecture :
# sfizz 1.2.3 et PawPaw 1.1 déclarent hostArchitectures="x86_64" alors que leurs binaires sont universels
# (x86_64 + arm64, vérifié le 2026-12-25 sur les paquets épinglés), et aucun des deux n'a de script d'installation.
# Chaque composant (*.pkg/Payload) va à SON install-location (PackageInfo), seulement sous /Library/Audio/Plug-Ins —
# sfizz : sfizz.lv2, sfizz.vst3, sfizz.component ; PawPaw : un composant par bundle LV2 (vitalium.lv2, mda.lv2…).
# Pas de reçu pkgutil (un paquet posé ainsi ne figure pas dans `pkgutil --pkgs`).
pkg_payloads() {
  local pkg="$1" name="$2" tmp comp loc entry n=0
  tmp="$(mktemp -d /tmp/golem-pkg.XXXX)" || return 1
  rmdir "$tmp"                                  # --expand-full veut un dossier qui n'existe pas encore
  pkgutil --expand-full "$pkg" "$tmp" >/dev/null || { rm -rf "$tmp"; return 1; }
  for comp in "$tmp"/*.pkg; do
    [ -d "$comp/Payload" ] || continue
    loc="$(sed -n 's/.*install-location="\([^"]*\)".*/\1/p' "$comp/PackageInfo" 2>/dev/null | head -1)"
    loc="${loc%/}"
    case "$loc" in
      /Library/Audio/Plug-Ins/?*) ;;
      *) warn "$name: $(basename "$comp") skipped (it installs to ${loc:-an unknown place})"; continue ;;
    esac
    mkdir -p "$loc" && ditto "$comp/Payload" "$loc" || { rm -rf "$tmp"; return 1; }
    # l'archive garde le propriétaire de celui qui l'a bâtie : dans /Library, root comme le reste — seulement ce qui
    # vient du paquet, pas les autres plugins du dossier
    chown root:wheel "$loc"
    for entry in "$comp/Payload"/* "$comp/Payload"/.[!.]*; do
      [ -e "$entry" ] || continue
      chown -R root:wheel "$loc/$(basename "$entry")"
    done
    n=$((n + 1))
  done
  rm -rf "$tmp"
  [ "$n" -gt 0 ]
}

# install_plugin_pkg <pkg> <nom> — les charges utiles d'abord ; en repli, l'installateur d'Apple (avec Rosetta si le
# paquet la demande). Rend 1 sans jamais arrêter le script : le moteur manquera, le reste s'installe.
install_plugin_pkg() {
  pkg_payloads "$1" "$2" && return 0
  warn "$2: the package could not be unpacked — trying Apple's installer"
  ensure_rosetta || { warn "$2: Rosetta could not be installed, and the package asks for it"; return 1; }
  installer -pkg "$1" -target / || { warn "$2: the package did not install"; return 1; }
}

# ── REAPER : l'image officielle, copiée dans /Applications ──
if [ "$DO_REAPER" = 1 ]; then
  say "REAPER $(pin reaper.version)"
  dmg="$(fetch reaper)" || exit 1
  mnt="$(mktemp -d /tmp/golem-reaper.XXXX)"
  mount_dmg "$dmg" "$mnt"
  app="$(find "$mnt" -maxdepth 1 -name 'REAPER*.app' | head -1)"
  [ -n "$app" ] || { unmount_dmg "$mnt"; fail "REAPER.app not found in the disk image"; }
  rm -rf /Applications/REAPER.app
  ditto "$app" /Applications/REAPER.app || { unmount_dmg "$mnt"; fail "cannot copy REAPER to /Applications"; }
  unmount_dmg "$mnt"
  rmdir "$mnt" 2>/dev/null
  xattr -dr com.apple.quarantine /Applications/REAPER.app 2>/dev/null || true
  ok "REAPER in /Applications"
fi

# ── NAM VST3 : le paquet officiel de l'image (le cœur ampli + baffle) ──
if [ "$DO_NAM" = 1 ]; then
  if [ -d "/Library/Audio/Plug-Ins/VST3/NeuralAmpModeler.vst3" ]; then
    ok "NAM VST3 already installed — kept as is"
  else
    say "Neural Amp Modeler $(pin nam_vst3.version) (VST3)"
    dmg="$(fetch nam_vst3)" || exit 1
    mnt="$(mktemp -d /tmp/golem-nam.XXXX)"
    mount_dmg "$dmg" "$mnt"
    pkg="$(find "$mnt" -maxdepth 2 -name '*.pkg' | head -1)"
    [ -n "$pkg" ] || { unmount_dmg "$mnt"; rmdir "$mnt"; fail "no installer package in the NAM disk image"; }
    installer -pkg "$pkg" -target / || { unmount_dmg "$mnt"; rmdir "$mnt"; fail "NAM: the package did not install"; }
    unmount_dmg "$mnt"
    rmdir "$mnt" 2>/dev/null
    [ -d "/Library/Audio/Plug-Ins/VST3/NeuralAmpModeler.vst3" ] || fail "NAM VST3 missing after its installer"
    ok "NAM VST3 in /Library/Audio/Plug-Ins/VST3"
  fi
  # build golem de NAM (lit les captures A2) par-dessus l'officiel ou un build golem plus ancien — NON VÉRIFIÉ sur un Mac. Le témoin vit À CÔTÉ du
  # bundle : un fichier ajouté dedans casserait sa signature.
  mark="/Library/Audio/Plug-Ins/VST3/.golem-nam-version"
  if [ "$(cat "$mark" 2>/dev/null)" != "$(pin nam_golem.version)" ]; then
    say "Neural Amp Modeler $(pin nam_golem.version) (golem build — plays A2 captures)"
    z="$(fetch nam_golem)" || exit 1
    tmp="$(mktemp -d /tmp/golem-namg.XXXX)"
    ditto -x -k "$z" "$tmp" || { rm -rf "$tmp"; fail "cannot open the golem NAM archive"; }
    [ -d "$tmp/NeuralAmpModeler.vst3" ] || { rm -rf "$tmp"; fail "no VST3 in the golem NAM archive"; }
    vst="/Library/Audio/Plug-Ins/VST3/NeuralAmpModeler.vst3"
    rm -rf "$vst.golem-prev"
    mv "$vst" "$vst.golem-prev" 2>/dev/null
    # golem remplace le NAM présent quel qu'il soit (l'officiel 0.7.13, un build golem plus ancien, ou un NAM posé par
    # l'utilisateur) : les captures A2 ont besoin de ce build — docs/platforms.md §5.2 dit encore « laissé tel quel »
    # une copie ratée ne laisse PAS « plus de NAM du tout » avec un témoin qui dit OK (audit macOS, 2026-11-04) :
    # l'officiel revient, le témoin n'est pas écrit, le passage suivant réessaie
    if ! ditto "$tmp/NeuralAmpModeler.vst3" "$vst"; then
      rm -rf "$vst"; mv "$vst.golem-prev" "$vst" 2>/dev/null; rm -rf "$tmp"
      fail "cannot install the golem NAM build — the official $(pin nam_vst3.version) is kept"
    fi
    # ditto -x garde le propriétaire de l'archive (l'utilisateur qui l'a bâtie) : dans /Library, root comme le reste
    chown -R root:wheel "$vst"
    xattr -dr com.apple.quarantine "$vst" 2>/dev/null
    # le bundle 0.8.2 porte « Icon\r » (l'icône Finder) et son double AppleDouble « ._Icon\r » à sa racine (vu dans
    # l'archive épinglée, 2026-12-25) : codesign refuse de sceller un bundle qui a un fichier à cet endroit
    rm -f "$vst/Icon" "$vst/Icon"$'\r' "$vst/._Icon"$'\r'
    codesign --force --deep -s - "$vst" >/dev/null 2>&1 \
      || warn "NAM: the ad-hoc signature failed — REAPER may refuse to load the plugin (codesign --force --deep -s - $vst)"
    printf '%s' "$(pin nam_golem.version)" > "$mark"
    rm -rf "$tmp" "$vst.golem-prev"
    ok "NAM $(pin nam_golem.version) in /Library/Audio/Plug-Ins/VST3"
  fi
fi

# ── AVL Drumkits : le moteur du bloc drumkit (paquet x42 signé, LV2, arm64 + x86_64) ──
if [ "$DO_AVL" = 1 ]; then
  if [ -d "/Library/Audio/Plug-Ins/LV2/avldrums.lv2" ]; then
    ok "AVL Drumkits already installed — kept as is"
  else
    say "AVL Drumkits $(pin avldrums.version) (x42, LV2)"
    pkg="$(fetch avldrums)" || exit 1
    install_pkg "$pkg" "AVL Drumkits"
    [ -d "/Library/Audio/Plug-Ins/LV2/avldrums.lv2" ] || fail "avldrums.lv2 missing after its installer"
    ok "AVL Drumkits in /Library/Audio/Plug-Ins/LV2"
  fi
fi

# ── sfizz : le moteur des kits SFZ (docs/drums-kit.md §6) — paquet sfizz-ui (AU + VST3 + LV2). NON VÉRIFIÉ sur Mac ──
if [ "$DO_SFIZZ" = 1 ]; then
  if [ -d "/Library/Audio/Plug-Ins/LV2/sfizz.lv2" ]; then
    ok "sfizz already installed — kept as is"
  else
    say "sfizz $(pin sfizz.version) (SFZTools, LV2 + VST3 + AU)"
    # le paquet déclare hostArchitectures=x86_64 (binaires universels) : posé par ses charges utiles, sans Rosetta.
    # Un échec est DIT et l'install continue : les kits SFZ et le piano Keys restent barrés.
    if ! pkg="$(fetch sfizz)"; then
      warn "sfizz not installed — SFZ drum kits and the Keys piano stay unavailable"
    elif ! install_plugin_pkg "$pkg" "sfizz" || [ ! -d "/Library/Audio/Plug-Ins/LV2/sfizz.lv2" ]; then
      warn "sfizz not installed (sfizz.lv2 missing afterwards) — SFZ drum kits and the Keys piano stay unavailable"
    else
      ok "sfizz in /Library/Audio/Plug-Ins (LV2, VST3, AU)"
    fi
  fi
fi

# ── Vitalium (PawPaw) : le moteur du bloc vital tant que le Vital officiel n'est pas là ──
# Le paquet PawPaw 1.1 (2021, non signé) déclare hostArchitectures=x86_64 alors que ses binaires sont
# universels : posé par ses charges utiles (pkg_payloads), Rosetta + `installer` seulement en repli. Un échec est
# DIT, l'install continue sans Vitalium : le bloc vital reste barré et la dernière page propose le Vital officiel.
if [ "$DO_VITALIUM" = 1 ]; then
  if [ -d "/Library/Audio/Plug-Ins/LV2/vitalium.lv2" ]; then
    ok "Vitalium already installed — kept as is"
  else
    say "Vitalium (PawPaw $(pin pawpaw.version), LV2)"
    if ! pkg="$(fetch pawpaw)"; then
      warn "Vitalium skipped — install the official Vital instead (last page)"
    elif ! install_plugin_pkg "$pkg" "PawPaw (Vitalium)" || [ ! -d "/Library/Audio/Plug-Ins/LV2/vitalium.lv2" ]; then
      warn "Vitalium not installed — install the official Vital instead (last page)"
    else
      ok "Vitalium in /Library/Audio/Plug-Ins/LV2"
    fi
  fi
fi

# Dragonfly Reverb : RETIRÉ (2026-11-27) — gfx-reverb joue Reverb, Plate et Room (docs/golem-fx-migration.md).

# Proteus (le bloc boost) : RETIRÉ (2026-11-15) — le bloc est retiré du catalogue (v48).

ok "system step done"
exit 0
