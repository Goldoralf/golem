#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# RÉGLAGES BASSE LATENCE DU SYSTÈME (Linux, 2026-11-28) — les options de démarrage qui enlèvent les PICS de retard que
# golem ne peut pas régler lui-même (cyclictest sur le portable de dev : pics de 200 à 330 µs avec les cœurs éveillés
# et les fils audio épinglés, bridge/cpu_tuning.py) :
#   threadirqs     chaque interruption matérielle devient un fil : on peut la ranger sous (ou au-dessus de) l'audio
#   preempt=full   le noyau peut être interrompu presque partout (les noyaux generic d'Ubuntu sont en « lazy »)
#   rtirq-init     donne aux fils d'interruption du son et de l'USB une priorité temps réel HAUTE (au-dessus des fils
#                  audio du moteur, 80) — il ne sert qu'avec threadirqs
#
#   ./provision/setup-lowlatency.sh            ce qu'il FERAIT, sans rien changer (par défaut)
#   ./provision/setup-lowlatency.sh --apply    pose les réglages (mot de passe sudo une fois) — effet au REDÉMARRAGE
#   ./provision/setup-lowlatency.sh --remove   les retire (et rtirq-init s'il l'a installé)
#   ./provision/setup-lowlatency.sh --status   ce qui est posé, ce qui est actif, s'il faut redémarrer
#
# PRUDENCE (c'est le démarrage de la machine) :
#   - /etc/default/grub n'est JAMAIS édité. Un fichier À PART, /etc/default/grub.d/60-golem-lowlatency.cfg, AJOUTE les
#     options à la ligne existante ; revenir en arrière = l'effacer puis update-grub (c'est --remove).
#   - Avant d'écrire /boot/grub/grub.cfg, la configuration est générée dans un fichier TEMPORAIRE et relue : les
#     options doivent y être sur les entrées Linux. Sinon rien n'est installé.
#   - Seulement Debian / Ubuntu / Mint (GRUB + update-grub). Ailleurs (Fedora, systemd-boot…) : il le dit et sort.
#   - Rien n'est fait sans --apply. golem ne pose jamais ces réglages tout seul.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CFG=/etc/default/grub.d/60-golem-lowlatency.cfg
MODE="${1:---dry-run}"

case "$MODE" in --dry-run|--apply|--remove|--status) ;; *)
  echo "usage: $0 [--dry-run|--apply|--remove|--status]"; exit 1 ;; esac

cmdline() { cat /proc/cmdline; }
has_token() { tr ' ' '\n' <<<"$1" | grep -qx "$2"; }

# ── ce que cette machine sait faire ──────────────────────────────────────────────────────────────────────────────
GRUB_OK=1
[ -f /etc/default/grub ] && command -v update-grub >/dev/null && command -v grub-mkconfig >/dev/null || GRUB_OK=0
KCFG="/boot/config-$(uname -r)"
DYNAMIC=0
grep -qx "CONFIG_PREEMPT_DYNAMIC=y" "$KCFG" 2>/dev/null && DYNAMIC=1
RT_KERNEL=0
grep -qx "CONFIG_PREEMPT_RT=y" "$KCFG" 2>/dev/null && RT_KERNEL=1

# les options voulues, moins celles que la ligne de base porte déjà (jamais de doublon)
BASE="$(. /etc/default/grub 2>/dev/null; echo "${GRUB_CMDLINE_LINUX_DEFAULT:-} ${GRUB_CMDLINE_LINUX:-}")"
WANT=()
has_token "$BASE" threadirqs || WANT+=(threadirqs)
if [ "$RT_KERNEL" = 0 ] && [ "$DYNAMIC" = 1 ]; then
  tr ' ' '\n' <<<"$BASE" | grep -q '^preempt=' || WANT+=(preempt=full)
fi

status() {
  local now; now="$(cmdline)"
  echo "Noyau            : $(uname -r) ($( [ "$RT_KERNEL" = 1 ] && echo "PREEMPT_RT" || { [ "$DYNAMIC" = 1 ] && echo "PREEMPT_DYNAMIC" || echo "préemption fixe"; } ))"
  echo "Ligne active     : $now"
  echo "Fichier golem    : $( [ -f "$CFG" ] && echo "posé ($CFG)" || echo "absent")"
  local pending=0
  if [ -f "$CFG" ]; then
    for t in threadirqs preempt=full; do
      if grep -q "$t" "$CFG" && ! has_token "$now" "$t"; then pending=1; fi
    done
  fi
  for t in threadirqs preempt=full; do
    echo "  $t : $(has_token "$now" "$t" && echo "ACTIF" || echo "inactif")"
  done
  echo "rtirq            : $(dpkg -s rtirq-init >/dev/null 2>&1 && echo "installé ($(systemctl is-active rtirq 2>/dev/null || echo '?'))" || echo "non installé")"
  [ "$pending" = 1 ] && echo "→ réglages posés, EN ATTENTE DE REDÉMARRAGE"
  return 0
}

if [ "$MODE" = "--status" ]; then status; exit 0; fi

if [ "$GRUB_OK" = 0 ]; then
  echo "Cette machine ne démarre pas par GRUB avec update-grub (Debian/Ubuntu/Mint) : rien à faire ici."
  echo "Les mêmes options (threadirqs preempt=full) se posent à la main dans son chargeur de démarrage."
  exit 0
fi

if [ "$MODE" = "--remove" ]; then
  . "$ROOT/provision/lib-receipt.sh"
  if [ -f "$CFG" ]; then
    echo "→ retrait de $CFG…"
    sudo rm -f "$CFG"
    echo "→ update-grub…"
    sudo update-grub
  else
    echo "· $CFG absent : rien à retirer côté démarrage"
  fi
  if dpkg -s rtirq-init >/dev/null 2>&1 && [ -f "$HOME/.local/share/golem/lowlatency-rtirq-installed" ]; then
    echo "→ rtirq-init (installé par ce script) : désinstallation…"
    sudo DEBIAN_FRONTEND=noninteractive apt-get remove -y rtirq-init
    rm -f "$HOME/.local/share/golem/lowlatency-rtirq-installed"
  fi
  echo "✓ retiré — effet au prochain redémarrage."
  exit 0
fi

# ── --dry-run / --apply ──────────────────────────────────────────────────────────────────────────────────────────
echo "Noyau : $(uname -r) — $( [ "$RT_KERNEL" = 1 ] && echo "PREEMPT_RT (preempt=full inutile)" || { [ "$DYNAMIC" = 1 ] && echo "PREEMPT_DYNAMIC : preempt=full possible" || echo "préemption fixe : preempt=full sans effet, non posé"; } )"
echo "Ligne de base (/etc/default/grub) : ${BASE# }"
if [ "${#WANT[@]}" = 0 ]; then
  echo "· options déjà présentes dans la ligne de base : rien à ajouter au démarrage"
else
  echo "· à AJOUTER au démarrage : ${WANT[*]}  (fichier $CFG, /etc/default/grub intouché)"
fi
NEED_RTIRQ=0
dpkg -s rtirq-init >/dev/null 2>&1 || NEED_RTIRQ=1
echo "· rtirq-init : $( [ "$NEED_RTIRQ" = 1 ] && echo "à installer (apt), réglages par défaut : son et USB en tête" || echo "déjà installé — laissé tel quel")"
echo "· effet : au prochain REDÉMARRAGE. Retour en arrière : $0 --remove"

if [ "$MODE" = "--dry-run" ]; then
  echo
  echo "Rien n'a été changé. Pour appliquer : $0 --apply"
  exit 0
fi

. "$ROOT/provision/lib-receipt.sh"
receipt prior kernel_cmdline "$(cmdline)" --string

if [ "${#WANT[@]}" -gt 0 ]; then
  # la configuration d'essai dans un dossier À ROOT : grub-mkconfig tourne en root, et un fichier de l'utilisateur dans
  # /tmp lui est refusé là où fs.protected_regular le protège (Ubuntu : 2) — premier essai sur le portable de dev,
  # 2026-11-28, échec muet
  TMPCFG="$(mktemp)"; TMPDIR_ROOT="$(sudo mktemp -d)"; TMPGRUB="$TMPDIR_ROOT/grub.cfg"; TMPLOG="$(mktemp)"
  trap 'rm -f "$TMPCFG" "$TMPLOG"; sudo rm -rf "$TMPDIR_ROOT"' EXIT
  {
    echo "# golem — réglages basse latence (provision/setup-lowlatency.sh, docs/rack-hardware.md)."
    echo "# AJOUTE des options à la ligne de /etc/default/grub, qui n'est pas modifiée."
    echo "# Revenir en arrière : provision/setup-lowlatency.sh --remove (ou effacer ce fichier, puis sudo update-grub)."
    echo "GRUB_CMDLINE_LINUX_DEFAULT=\"\$GRUB_CMDLINE_LINUX_DEFAULT ${WANT[*]}\""
  } > "$TMPCFG"
  bash -n "$TMPCFG"                                      # la syntaxe, avant tout
  echo "→ pose de $CFG…"
  sudo install -d -m 0755 /etc/default/grub.d
  ex=$(receipt_existed "$CFG")
  sudo install -o root -g root -m 0644 "$TMPCFG" "$CFG"
  receipt_add "$CFG" file system --owner root $ex
  # la configuration générée À PART d'abord : les options doivent y être, sur les entrées Linux
  echo "→ vérification : grub-mkconfig dans un fichier temporaire…"
  if ! sudo grub-mkconfig -o "$TMPGRUB" >"$TMPLOG" 2>&1; then
    echo "✗ grub-mkconfig a échoué avec le fichier golem — il est retiré, rien d'autre n'a changé. Ce qu'il a dit :"
    tail -n 15 "$TMPLOG" | sed 's/^/    /'
    sudo rm -f "$CFG"; exit 1
  fi
  for t in "${WANT[@]}"; do
    if ! sudo grep -E "^\s*linux\s" "$TMPGRUB" | grep -q -- "$t"; then
      echo "✗ « $t » absent des entrées Linux générées — le fichier golem est retiré, rien d'autre n'a changé"
      sudo rm -f "$CFG"; exit 1
    fi
  done
  echo "→ update-grub…"
  sudo update-grub
fi

if [ "$NEED_RTIRQ" = 1 ]; then
  echo "→ rtirq-init…"
  receipt apt-snapshot before
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y rtirq-init
  receipt apt-snapshot after
  receipt apt-requested rtirq-init
  mkdir -p "$HOME/.local/share/golem"
  : > "$HOME/.local/share/golem/lowlatency-rtirq-installed"   # --remove ne désinstalle QUE ce que ce script a posé
fi

echo "✓ OK — redémarre la machine pour que ces réglages s'appliquent. Puis : $0 --status"
