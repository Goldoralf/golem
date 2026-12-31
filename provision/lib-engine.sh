# SPDX-License-Identifier: GPL-3.0-or-later
# Le MOTEUR AUDIO choisi, pour les scripts du lanceur (start.sh, golem stop/status) — docs/ardour-plan.md §7c, lot A2.1.
# Le choix vit dans config/engine.json (bridge/engines.py, seul lecteur) ; GOLEM_ENGINE le force (DEV seulement, comme
# côté bridge : bridge/engine/__init__.py). REAPER garde ses fonctions dans lib-reaper.sh ; ici, ce qui dépend du moteur.

# l'id du moteur choisi : reaper (défaut) ou ardour (le Golem Engine)
golem_engine() {
  local here="${1:?racine golem}"
  if [ -n "${GOLEM_ENGINE:-}" ]; then echo "$GOLEM_ENGINE"; return; fi
  python3 -c "import sys; sys.path.insert(0, sys.argv[1]); from bridge import engines; print(engines.current(root=sys.argv[1]) or 'reaper')" \
    "$here" 2>/dev/null || echo reaper
}

# le PID du Golem Engine de CE golem (presets/.engine.pid, écrit par golem-engine/golem/engine/run.sh), s'il vit
golem_engine_pid() {
  local here="${1:?racine golem}" p
  p=$(cat "$here/presets/.engine.pid" 2>/dev/null) || return 0
  [ -n "$p" ] && [ -r "/proc/$p/cmdline" ] || return 0
  [ "$(awk '{print $3}' "/proc/$p/stat" 2>/dev/null)" = Z ] && return 0
  tr '\0' '\n' < "/proc/$p/cmdline" | head -2 | grep -q 'luasession$' && echo "$p"
}

# lance le Golem Engine (session, backend, carte : GOLEM_ENGINE_SESSION / _BACKEND / _DEVICE), journal /tmp/golem-engine.log
start_golem_engine() {
  local here="${1:?racine golem}"
  # GOLEM_ENGINE_DIR, sinon un arbre de dev, sinon le paquet installé (provision/golem_engine.py engine_dir)
  local dir="${GOLEM_ENGINE_DIR:-}"
  if [ -z "$dir" ]; then
    dir="$HOME/golem-engine"
    [ -f "$dir/golem/engine/run.sh" ] || { [ -f "$HOME/opt/golem-engine/golem/engine/run.sh" ] && dir="$HOME/opt/golem-engine"; }
  fi
  # la session vit DANS golem (sets/, état local comme sets/golem-set.rpp) : rien hors de l'install, rien à noter au reçu
  local session="${GOLEM_ENGINE_SESSION:-$here/sets/golem-engine}"
  local log="${GOLEM_ENGINE_LOG:-/tmp/golem-engine.log}"
  if [ -n "$(golem_engine_pid "$here")" ]; then echo "→ Golem Engine déjà ouvert"; return 0; fi
  if [ ! -x "$dir/golem/engine/run.sh" ]; then echo "⚠ Golem Engine introuvable ($dir/golem/engine/run.sh)"; return 1; fi
  echo "=== $(date '+%F %T') lancement du Golem Engine ($dir) ===" >> "$log"
  # la carte ACTIVE de golem en ALSA (bridge/engine/ardour.py card_device) ; sans carte connue : le pilote factice
  local device="${GOLEM_ENGINE_DEVICE-$(python3 -c "import sys; sys.path.insert(0, sys.argv[1]); from bridge.engine.ardour import card_device; print(card_device() or '')" "$here" 2>/dev/null)}"
  local backend="${GOLEM_ENGINE_BACKEND:-$([ -n "$device" ] && echo ALSA || echo "None (Dummy)")}"
  # la paire où golem revient sur une console (XR18 : 17/18) : le bridge la donnait à ses relances, pas ce lanceur — au
  # démarrage de l'ordinateur, golem revenait sur 1/2 (premier vrai démarrage d'un golem dédié, 2026-12-31)
  local main_out="${GOLEM_ENGINE_MAIN_OUT-$(python3 -c "import sys; sys.path.insert(0, sys.argv[1]); from bridge.engine.ardour import main_out_env; print(main_out_env().get('GOLEM_ENGINE_MAIN_OUT', ''))" "$here" 2>/dev/null)}"
  # le moteur ne part jamais en swap : provision/golem-mlock.c, précompilé par install-golem-engine.sh (GOLEM_ENGINE_MLOCK=0 le coupe)
  local shim="$HOME/.local/lib/golem/libgolem-mlock.so" preload=""
  if [ "${GOLEM_ENGINE_MLOCK:-1}" != 0 ] && [ -f "$shim" ]; then preload="$shim"; fi
  GOLEM_ENGINE_MAIN_OUT="$main_out" LD_PRELOAD="$preload" setsid nohup bash "$dir/golem/engine/run.sh" "$here" "$session" "$backend" "$device" >>"$log" 2>&1 < /dev/null &
  echo "→ Golem Engine lancé (journal $log)"
}

# arrête le Golem Engine de ce golem et attend sa mort réelle — 10 s au plus
stop_golem_engine() {
  local here="${1:?racine golem}" p i
  p=$(golem_engine_pid "$here")
  [ -n "$p" ] || return 0
  kill "$p" 2>/dev/null || true
  for i in $(seq 1 50); do [ -z "$(golem_engine_pid "$here")" ] && return 0; sleep 0.2; done
  echo "⚠ le Golem Engine ne s'est pas arrêté en 10 s"
  return 1
}

# LE MODE PERFORMANCE RENDU À L'ARRÊT (bridge/routes_system.py, wants_boost — 2026-11-17) : golem passe le processeur en
# performance tant qu'il tourne et note qu'il l'a fait (presets/.perf-prev = le gouverneur d'avant). À `golem stop`, le
# mode d'avant revient : le PC redevient un PC. Sans la marque, golem n'a rien allumé : on ne touche à rien. Jamais
# fatal (sans règle sudo, le mode reste — il était de toute façon posé à la main).
golem_perf_restore() {
  local here="${1:?racine golem}" mark prev script
  mark="$here/presets/.perf-prev"
  [ -f "$mark" ] || return 0
  prev="$(cat "$mark" 2>/dev/null)"
  rm -f "$mark"
  [ "$prev" = performance ] && return 0
  script=/usr/local/sbin/golem-perf-mode
  [ -x "$script" ] || script="$here/provision/perf-mode.sh"
  sudo -n "$script" off >/dev/null 2>&1 && echo "→ mode performance rendu (${prev:-powersave})" || true
}

# LE RATTRAPAGE DU GOLEM ENGINE APRÈS UNE MISE À JOUR (docs/update.md §3 bis, 2026-11-27) : Settings ▸ About ▸ Update
# pose le code d'une release, pas son moteur. Si le PAQUET installé (~/opt/golem-engine) n'est pas à la version que ce
# code épingle (provision/golem_engine.py --needed : jamais un arbre de dev, jamais quand aucun moteur n'est installé),
# il est téléchargé et posé (pose atomique, l'ancien gardé en .prev) PENDANT que le moteur tourne encore : la coupure
# du son se limite au redémarrage qui suit, fait par l'appelant (start.sh). Sans réseau (sonde de 5 s), rien : nouvel
# essai au prochain démarrage. Jamais fatal. GOLEM_ENGINE_CATCH_UP=0 le coupe (bancs, tests).
#   golem_engine_catch_up <racine de golem>   -> 0 si un moteur neuf vient d'être posé, 1 sinon
golem_engine_catch_up() {
  local here="${1:?racine golem}"
  [ "${GOLEM_ENGINE_CATCH_UP:-1}" = 0 ] && return 1
  python3 "$here/provision/golem_engine.py" --needed >/dev/null 2>&1 || return 1
  if ! curl -fsI --max-time 5 https://github.com >/dev/null 2>&1; then
    echo "→ Golem Engine : une version plus récente est épinglée, pas de réseau — nouvel essai au prochain démarrage"
    return 1
  fi
  echo "→ Golem Engine : la version épinglée a changé — installation…"
  if "$here/provision/install-golem-engine.sh"; then
    return 0
  fi
  echo "⚠ Golem Engine non mis à jour — l'ancien reste en service ; nouvel essai au prochain démarrage"
  return 1
}
