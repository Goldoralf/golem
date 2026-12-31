#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Autorise l'app à éteindre et à redémarrer CETTE machine (docs/installer.md §4). Posé par install.sh sur toute
# installation Linux ; l'app ne montre les boutons que sur un golem DÉDIÉ (il démarre avec la machine, sans fenêtre).
# `golem autostart on`, lancé dans un terminal, l'appelle aussi : une machine installée avant le 2026-12-31.
#   ./provision/setup-power-sudo.sh   (demande ton mot de passe sudo une fois)
#
# Pourquoi : golem démarré au boot n'a pas de session graphique ; logind lui refuse alors l'extinction (« challenge »).
# Patron de setup-perf-sudo.sh : sudoers vise une copie ROOT-OWNED, bornée à trois verbes, jamais un script du dépôt.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SBIN=/usr/local/sbin/golem-power
. "$ROOT/provision/lib-receipt.sh"
USER_NAME="$(id -un)"
TMP="$(mktemp)"; trap 'rm -f "$TMP"' EXIT
echo "→ copie root-owned $SBIN…"
sudo install -o root -g root -m 0755 "$ROOT/provision/power.sh" "$SBIN"
receipt_add "$SBIN" file system --owner root
cat > "$TMP" <<EOF
# golem — boutons « Shut down golem » et « Restart golem ». Généré par provision/setup-power-sudo.sh.
$USER_NAME ALL=(root) NOPASSWD: $SBIN check, $SBIN poweroff, $SBIN reboot
EOF
echo "→ validation de la syntaxe…"
sudo visudo -cf "$TMP"
sudo install -m 0440 "$TMP" /etc/sudoers.d/golem-power
receipt_add /etc/sudoers.d/golem-power file system --owner root
sudo -n "$SBIN" check && echo "✓ golem peut éteindre et redémarrer cette machine."
