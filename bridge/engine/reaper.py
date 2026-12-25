# SPDX-License-Identifier: GPL-3.0-or-later
"""REAPER derrière le contrat (docs/ardour-plan.md §2, étape A1 : AUCUN changement de comportement).

Commandes : la file + le slot presets/.command.json lus par golem_watch.lua (bridge/commands.py, inchangé).
Chemin rapide : le lien OSC (bridge/reaper_osc.py, inchangé), device reaper/OSC/golem.ReaperOSC.
"""
import logging

from .. import config as C
from .base import EngineAdapter

log = logging.getLogger("golem.engine")

# actions natives de REAPER (numéros de commande)
_TRANSPORT = {"play": 1007, "pause": 1008, "stop": 1016, "start": 40042}
_REFRESH_SURFACES = 41743            # « Control surface: refresh all surfaces »


class ReaperEngine(EngineAdapter):
    id = "reaper"
    actions = None                   # le vocabulaire des commandes est celui de golem_watch.lua

    def __init__(self, link=None):
        self._link = link
        self._on_message = None

    # ── commandes ────────────────────────────────────────────────────────────────────────
    def _send(self, cmd):
        from .. import commands
        return commands.enqueue(cmd)

    # ── lien OSC ─────────────────────────────────────────────────────────────────────────
    @property
    def link(self):
        """Le lien OSC, créé au premier usage (le port de retour ne s'ouvre qu'à start_feedback)."""
        if self._link is None:
            from ..reaper_osc import ReaperLink
            self._link = ReaperLink(C.REAPER_OSC_HOST, C.REAPER_OSC_SEND_PORT, C.BRIDGE_OSC_RECV_PORT,
                                    self._dispatch)
        return self._link

    def _dispatch(self, address, args):
        if self._on_message:
            self._on_message(address, args)

    def start_feedback(self, on_message):
        self._on_message = on_message
        self.link.start()

    def stop_feedback(self):
        if self._link:
            self._link.stop()

    def set_fx_param(self, track, fx, param, norm):
        return self.link.set_fx_param(track, fx, param, norm)

    def set_track_volume(self, track, value):
        return self.link.set_track_volume(track, value)

    def set_track_mute(self, track, muted):
        return self.link.set_track_mute(track, muted)

    def transport(self, op):
        return self.link.trigger_action(_TRANSPORT[op])

    def refresh(self):
        return self.link.trigger_action(_REFRESH_SURFACES)

    def trigger_action(self, command_id):
        """Propre à REAPER : une action par son numéro ou son nom (_RS…). Hors contrat."""
        return self.link.trigger_action(command_id)

    # ── cycle de vie ─────────────────────────────────────────────────────────────────────
    def pid(self):
        from .. import monitors
        return monitors._reaper_pid()

    def talking(self):
        """REAPER parle par son OSC — mais il se tait quand rien ne bouge (aucun signal aux entrées : pas de vumètre), et
        le bridge le croyait muet : « REAPER not answering » ouvert après chaque rechargement du bridge sur un rack au
        repos (mesuré 2026-11-10, deux incidents, REAPER accusait pourtant chaque commande). Le battement de
        golem_clock.lua (presets/.clock.json, réécrit en continu ; toutes les boucles Lua partagent un contexte, donc
        golem_watch vit aussi) suffit à dire OUI. Son absence ne dit rien : on retombe sur le trafic OSC (None)."""
        import os
        import time
        try:
            if time.time() - os.stat(os.path.join(C.PRESETS_DIR, ".clock.json")).st_mtime < 6.0:
                return True
        except OSError:
            pass
        return None

    def ready_since(self, t0):
        from .. import monitors
        return monitors._watch_started_since(t0)        # golem_watch.lua a écrit « démarré » dans .watch.log

    def stop(self, timeout=12.0):
        """Arrête le REAPER de CE rack (jamais celui d'un banc) et attend sa mort réelle (il sauve sa config d'abord)."""
        import os
        import signal
        import sys
        if sys.platform in ("win32", "darwin"):
            return self._stop_desktop(max(timeout, 30.0))
        from .. import routes_system
        for pid in routes_system._rack_reaper_pids():
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
        return routes_system._wait_reaper_dead(timeout)

    # ── BASCULE VERS LE GOLEM ENGINE : REAPER RESTAIT OUVERT (Windows, 2026-11-20) ──
    # La voie Linux cherche REAPER par pgrep et /proc : sous Windows elle ne trouvait rien, n'arrêtait rien et
    # concluait « mort ». Le Golem Engine démarrait alors à côté d'un REAPER vivant, les deux sur la Volt (pilote
    # multi-client) : craquements sur chaque preset, aucun xrun d'un côté comme de l'autre. Ici, la voie du bureau :
    # fermeture POLIE (projet enregistré, WM_CLOSE / Apple Event), forcée seulement si REAPER est figé.
    def _stop_desktop(self, timeout):
        import time
        from provision import desktop
        from provision.desktop_window import force_close_reaper, reaper_hung, request_reaper_close
        pids = desktop.reaper_pids() - desktop.bench_reaper_pids()     # jamais le REAPER d'un banc
        if not pids:
            return True
        if reaper_hung(pids, seconds=5.0):
            force_close_reaper(pids)
        else:
            from .. import desktop_audio
            try:
                desktop_audio.save_project_in_place()   # sinon « Save project? » bloque la fermeture
            except Exception:
                pass
            request_reaper_close(pids)
        end = time.time() + timeout
        while time.time() < end:
            if not desktop.reaper_running():
                return True
            time.sleep(0.3)
        import sys
        if sys.platform == "darwin" and force_close_reaper(pids):
            # le « quit » par Apple Event n'a rien fait (autorisation refusée, boîte modale) : terminé
            end = time.time() + 6
            while time.time() < end:
                if not desktop.reaper_running():
                    return True
                time.sleep(0.3)
        return False

    def restart(self, why="requested"):
        """Linux : SIGTERM au REAPER du rack, attente de sa mort, provision/start.sh (routes_system). Windows/macOS :
        on réapplique les réglages audio en cours, ce qui relance REAPER avec eux (desktop_audio)."""
        import sys
        if sys.platform in ("win32", "darwin"):
            from .. import desktop_audio
            current = desktop_audio.settings()
            if sys.platform == "win32" and current.get("driver") not in (current.get("drivers") or ()):
                # AUCUN PILOTE ASIO choisi (ou installé) : rien à réappliquer — et start_apply refusait (« Choose an
                # installed ASIO driver »), si bien qu'on ne pouvait pas passer du Golem Engine à REAPER sur un PC sans
                # carte ASIO (VM Windows 11, 2026-11-23), alors que `golem desktop` y démarre REAPER sans carte (Dummy
                # Audio). On fait comme lui : REAPER sur le projet de golem, la carte se choisit dans Settings ▸ Soundcard.
                from provision import desktop
                if desktop.reaper_running():
                    self.stop()
                desktop.launch_reaper(desktop_audio._reopen_args(desktop.reaper_binary(), None), cwd=str(desktop.ROOT))
                return {"ok": True, "restarting": True, "audio": "none"}
            keys = ("sample_rate", "sample_rate_use", "buffer_size", "buffer_size_use")
            keys += (("driver", "input_first", "input_last", "output_first", "output_last")
                     if sys.platform == "win32" else ("input_device", "output_device"))
            apply = desktop_audio.start_apply({key: current[key] for key in keys}, ensure_running=True)
            return {"ok": True, "restarting": True, "apply": apply}
        from .. import routes_system
        routes_system._restart_reaper_async(why=why)
        return {"ok": True, "restarting": True}

    def xruns(self):
        """Linux : les xruns que REAPER signale (golem_clock.lua, champ `xruns` de presets/.clock.json, compté depuis le
        lancement de REAPER). Le journal du noyau ne les voit pas : « Dropouts » restait à 0 pendant que le son craquait
        (2026-11-24). Windows/macOS : None, golem_desktop_audio.lua les compte déjà (monitors._read_kernel_xruns).
        Témoin illisible un instant (réécriture, relance) : on rend la dernière valeur lue — un None ferait retomber le
        total au seul noyau, et la remontée suivante passerait pour une rafale."""
        import json
        import os
        import sys
        if sys.platform in ("win32", "darwin"):
            return None
        try:
            with open(os.path.join(C.PRESETS_DIR, ".clock.json"), encoding="utf-8") as f:
                n = json.load(f).get("xruns")
            if isinstance(n, int) and n >= 0:
                self._xruns = n
        except (OSError, ValueError, AttributeError):
            pass
        return getattr(self, "_xruns", None)

    def audio(self):
        from ..routes_system import _read_bsize           # reaper.ini (Linux) ou la carte réelle (Windows/macOS)
        return {"buffer": _read_bsize()}

    def keep_audio(self, audio):
        """CHAQUE MOTEUR GARDE SON BUFFER (2026-11-25). Sous Windows/macOS, golem sème reaper.ini sans « Request block
        size » (asio_bsize_use=0) : REAPER prend alors la taille que PRÉFÈRE le pilote — et un pilote Thesycon (UA Volt)
        retient la dernière taille demandée par n'importe quel programme (mesuré : son registre est passé de 512 à 256 et
        retour au fil des réglages du Golem Engine). Revenu après une bascule, REAPER héritait donc du buffer de l'autre
        moteur. Ici, REAPER arrêté (sinon il réécrit reaper.ini en quittant), le buffer qu'il jouait est DEMANDÉ
        explicitement. Linux : linux_audio_bsize est déjà explicite."""
        import sys
        b = (audio or {}).get("buffer")
        if sys.platform not in ("win32", "darwin") or not isinstance(b, int) or b <= 0:
            return
        from .. import desktop_audio
        cur = desktop_audio.settings()
        if cur.get("buffer_size_use") and cur.get("buffer_size") == b:
            return
        section, key, use = (("audioconfig", "asio_bsize", "asio_bsize_use") if sys.platform == "win32"
                             else ("REAPER", "coreaudiobs", "coreaudiobsuse"))
        desktop_audio.apply_ini(section, {key: str(b), use: "1"})
        log.info(f"REAPER : buffer {b} gardé pour son retour (reaper.ini)")

    def version(self):
        from ..rigstatus import reaper_version
        return reaper_version()
