#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Copié en /usr/local/sbin/golem-power, à root (provision/setup-power-sudo.sh). `check` ne fait rien : il répond que
# l'autorisation est là. Aucun autre argument n'est accepté.
case "${1:-}" in
  check)    exit 0 ;;
  poweroff) exec /usr/bin/systemctl poweroff ;;
  reboot)   exec /usr/bin/systemctl reboot ;;
  *)        echo "usage: golem-power check|poweroff|reboot" >&2; exit 2 ;;
esac
