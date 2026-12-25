#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""L'ASSEMBLEUR d'une prise du Golem Engine (docs/ardour-plan.md §7d, lot 3). Lancé par le veilleur du moteur à
l'arrêt d'une prise, HORS de lui : assembler une répète d'une heure ne doit figer ni les scènes ni les stomps.

Ardour écrit un fichier MONO PAR CANAL dans sa session (« Mix-1%L.wav », « Mix-1%R.wav ») ; golem range une prise
comme REAPER le fait — `recordings/perf-<date>/<Piste>.wav` (multipiste) ou `recordings/perf-<date>.wav` (mix seul),
un fichier stéréo par piste stéréo. Le veilleur dit ce qu'il a écrit dans presets/.engine-take.json :
    {root, file, mode, started_at, sample_rate,
     tracks: [{name, segments: [{pos, len, files: [gauche, droite] | [mono]}]}]}
Ici : deux fichiers -> un WAV stéréo (ffmpeg, sans ré-encodage du son : mêmes échantillons, même format) ; un seul ->
déplacé. Une prise mise EN PAUSE par un rappel de preset (le moteur ne refait pas ses routes en enregistrant) porte
plusieurs SEGMENTS par piste : chacun est posé à sa position (en échantillons, comptée depuis le premier segment de
la prise, toutes pistes confondues) et le trou reste du silence — les pistes d'une prise restent alignées entre elles. Puis presets/.perf.json dit la prise FINIE — c'est ce que le bridge attend pour écrire take.json. Une erreur
est dite dans ce même fichier (`error`), jamais tue.

Autonome exprès (bibliothèque standard seulement) : le veilleur le lance par son chemin, sans importer le bridge.

    take_finalize.py <presets/.engine-take.json>
"""
import contextlib
import json
import os
import shutil
import subprocess
import sys
import wave


FFMPEG_MISSING = "ffmpeg is not installed"


def find_ffmpeg(name="ffmpeg"):
    """Le chemin de ffmpeg, ou le nom nu. LA MÊME RÈGLE que bridge/config.py `ffmpeg()` (ce fichier ne peut pas
    importer le bridge) : GOLEM_FFMPEG_DIR, native/ffmpeg/bin/ du dépôt, le PATH, puis les emplacements habituels
    qu'un moteur lancé hors terminal ne voit pas dans son PATH (Windows/macOS n'ont aucun installateur qui le pose)."""
    exe = name + (".exe" if sys.platform == "win32" else "")
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    dirs = [d for d in (os.environ.get("GOLEM_FFMPEG_DIR"), os.path.join(root, "native", "ffmpeg", "bin")) if d]
    for d in dirs:
        if os.path.isfile(os.path.join(d, exe)):
            return os.path.join(d, exe)
    found = shutil.which(name)
    if found:
        return found
    more = ([r"C:\ffmpeg\bin"] if sys.platform == "win32"
            else ["/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin"] if sys.platform == "darwin" else [])
    for d in more:
        if os.path.isfile(os.path.join(d, exe)):
            return os.path.join(d, exe)
    return name


class FfmpegMissing(RuntimeError):
    pass


def sample_format(path):
    """Le codec PCM du fichier source (16, 24 ou 32 bits flottants) : la prise garde le format du moteur."""
    try:
        with wave.open(path, "rb") as w:
            return {2: "pcm_s16le", 3: "pcm_s24le", 4: "pcm_s32le"}.get(w.getsampwidth(), "pcm_s24le")
    except (wave.Error, OSError, EOFError):
        return "pcm_f32le"                       # `wave` ne lit pas le flottant : c'est le format par défaut d'Ardour


def command(segments, origin, target, ffmpeg="ffmpeg", codec=None):
    """La commande ffmpeg d'UNE piste : chaque segment joint en stéréo s'il a deux fichiers, retardé de sa position
    (en échantillons, depuis `origin`), puis la somme — des segments qui ne se recouvrent pas, donc sans mélange."""
    inputs, chains, outs = [], [], []
    for i, seg in enumerate(segments):
        first = len(inputs) // 2
        for f in seg["files"]:
            inputs += ["-i", f]
        n = len(seg["files"])
        src = f"[{first}:a]" if n == 1 else f"[{first}:a][{first + 1}:a]join=inputs=2:channel_layout=stereo[j{i}];[j{i}]"
        delay = max(0, int(seg.get("pos") or 0) - origin)
        # deux segments qui se RECOUVRENT (la reprise d'une prise en pause peut partir quelques millisecondes avant la
        # fin du segment d'avant) : le premier est coupé où commence le suivant — sommés, ils doubleraient le son
        nxt = segments[i + 1] if i + 1 < len(segments) else None
        # CHAQUE segment est coupé à la longueur de SA RÉGION : le fichier du moteur en contient davantage (il écrit
        # encore un instant après la pause — mesuré 2026-11-17 : une seconde de DI doublée à la reprise)
        keep = int(seg.get("len") or 0)
        if nxt:
            room = int(nxt.get("pos") or 0) - int(seg.get("pos") or 0)
            keep = min(keep, room) if keep > 0 else room
        cut = f"atrim=end_sample={keep}," if keep > 0 and len(segments) > 1 else ""
        chains.append(f"{src}{cut}adelay=delays={delay}S:all=1[s{i}]" if delay else f"{src}{cut}anull[s{i}]")
        outs.append(f"[s{i}]")
    graph = ";".join(chains)
    graph += f";{''.join(outs)}amix=inputs={len(outs)}:normalize=0:dropout_transition=0[a]" if len(outs) > 1 else ""
    last = "[a]" if len(outs) > 1 else "[s0]"
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", graph, "-map", last,
            # un chunk BWF `bext` VIDE dès l'assemblage : le bridge y écrit l'heure de la prise (take_clock) sans
            # recopier un fichier de plusieurs Go pour en insérer un
            "-c:a", codec or sample_format(segments[0]["files"][0]), "-write_bext", "1", target]


def assemble(segments, origin, target, ffmpeg=None, codec=None):
    """Un fichier de la prise. Un seul segment mono qui part à l'origine : simplement déplacé. Lève en cas d'échec.
    `codec` impose le format (un rendu que le bridge relit : voir finalize) — alors jamais de simple déplacement."""
    os.makedirs(os.path.dirname(target), exist_ok=True)
    files = [f for seg in segments for f in seg["files"]]
    if not codec and len(segments) == 1 and len(files) == 1 and int(segments[0].get("pos") or 0) <= origin:
        try:
            os.replace(files[0], target)
        except OSError:
            # Windows : le moteur garde ses fichiers de prise OUVERTS — ni renommage ni suppression (WinError 32). On
            # copie, et la source reste au moteur ; shutil.move copiait puis LEVAIT sur la suppression, et la prise
            # entière était perdue à mi-chemin (2026-11-19, banc Windows : 3 fichiers sur 6, « could not be assembled »)
            tmp = target + ".part.wav"
            shutil.copyfile(files[0], tmp)
            os.replace(tmp, target)
            with contextlib.suppress(OSError):
                os.remove(files[0])
        return
    tmp = target + ".part.wav"
    try:
        r = subprocess.run(command(segments, origin, tmp, ffmpeg or find_ffmpeg(), codec), capture_output=True, text=True)
    except FileNotFoundError:
        # Windows/macOS sans ffmpeg : la raison en clair ; les fichiers du moteur restent là (rien n'est libéré)
        raise FfmpegMissing(FFMPEG_MISSING) from None
    if r.returncode != 0 or not os.path.isfile(tmp):
        raise RuntimeError((r.stderr or "ffmpeg failed").strip()[-300:])
    os.replace(tmp, target)
    for f in files:
        try:
            os.remove(f)
        except OSError:
            pass


def read_smf(data):
    """Les messages de jeu d'un Standard MIDI File (octets) : (division, [(tick, octets du message)]), triés. Notes,
    contrôleurs, pitch bend, pression, programmes ; les méta et les SysEx sont sautés. Lève ValueError."""
    if len(data) < 14 or data[:4] != b"MThd":
        raise ValueError("not a Standard MIDI File")
    division = int.from_bytes(data[12:14], "big")
    if division >= 0x8000 or division == 0:
        raise ValueError("unsupported time division")
    out, i = [], 8 + int.from_bytes(data[4:8], "big")
    while i + 8 <= len(data):
        kind, size = data[i:i + 4], int.from_bytes(data[i + 4:i + 8], "big")
        j, end = i + 8, i + 8 + size
        i = end
        if kind != b"MTrk":
            continue
        tick, status = 0, 0

        def vlq(j):
            v = 0
            while True:
                b = data[j]
                j += 1
                v = (v << 7) | (b & 0x7F)
                if not b & 0x80:
                    return v, j
        while j < end:
            d, j = vlq(j)
            tick += d
            b = data[j]
            if b == 0xFF:                                  # méta : type, longueur, données
                n, k = vlq(j + 2)
                j = k + n
            elif b in (0xF0, 0xF7):                        # SysEx
                n, k = vlq(j + 1)
                j = k + n
            else:
                if b & 0x80:
                    status, j = b, j + 1
                n = 1 if (status & 0xF0) in (0xC0, 0xD0) else 2
                out.append((tick, bytes([status]) + data[j:j + n]))
                j += n
    out.sort(key=lambda e: e[0])
    return division, out


def _song_tempo(tempo, origin, rate):
    """La carte de tempo de la CHANSON qui jouait pendant la prise (docs/bars-format.md §6), vue depuis la prise :
    [(secondes depuis le 1er échantillon, bpm)], triée, le premier point à 0 — ou None. `tempo` = [[échantillon de
    session, bpm], …], relevée par le veilleur au départ de la prise (les stems sont posés à 0 : la session EST la
    chanson)."""
    pts = []
    for p in tempo or []:
        try:
            smp, b = int(p[0]), float(p[1])
        except (TypeError, ValueError, IndexError):
            continue
        if b > 0:
            pts.append(((smp - origin) / float(rate), b))
    if not pts:
        return None
    pts.sort()
    first = max((x for x in pts if x[0] <= 0), default=pts[0])
    out = [(0.0, first[1])] + [x for x in pts if x[0] > 0]
    return out if len(out) > 1 else None


def _quarters(segs, t):
    """Les noires écoulées de 0 à `t` secondes sur une carte [(s, bpm)] à paliers."""
    q = 0.0
    for i, (s0, b) in enumerate(segs):
        s1 = segs[i + 1][0] if i + 1 < len(segs) else None
        if t <= s0:
            break
        q += ((min(t, s1) if s1 is not None else t) - s0) * b / 60.0
    return q


def write_midi(segments, origin, rate, bpm, target, ppq=960, tempo=None):
    """Le MIDI joué pendant la prise, en UN fichier (format 0) calé sur la prise : le tick 0 est son premier échantillon.
    Chaque segment est un fichier du moteur, en temps musical au tempo de la session (`bpm`, fixe) : on le remet en
    secondes, à sa place, puis en ticks au même tempo — écrit en tête, comme le fait golem_perfrec sous REAPER, pour
    que la partition retombe sur la grille. Rend le nombre de NOTES ; zéro : aucun fichier (un fichier sans une frappe
    est un mensonge bien formé — docs/pitfalls).
    UNE CHANSON À PLUSIEURS TEMPOS (`tempo`, docs/bars-format.md §6) : la session garde un tempo fixe (`bpm`, celui des
    fichiers du moteur), mais la partition suit la chanson — un événement de tempo à chaque section traversée, et les
    ticks comptés sur la carte, comme golem_perfrec sous REAPER."""
    bpm = float(bpm) if bpm and float(bpm) > 0 else 120.0
    song = _song_tempo(tempo, origin, rate)
    events = []
    for seg in segments:
        with open(seg["files"][0], "rb") as f:
            division, evs = read_smf(f.read())
        base = max(0, int(seg.get("pos") or 0) - origin) / float(rate)
        length = int(seg.get("len") or 0) / float(rate)
        for tick, msg in evs:
            t = tick / division * 60.0 / bpm
            if length and t > length + 0.5:               # au-delà de la région : pas dans la prise
                continue
            at = base + t
            events.append((round((_quarters(song, at) if song else at * bpm / 60.0) * ppq), msg))
    events.sort(key=lambda e: e[0])
    notes = sum(1 for _t, m in events if (m[0] & 0xF0) == 0x90 and len(m) > 2 and m[2] > 0)
    if not notes:
        return 0

    def vlq(v):
        out = [v & 0x7F]
        while v > 0x7F:
            v >>= 7
            out.append((v & 0x7F) | 0x80)
        return bytes(reversed(out))
    def tempo_meta(b):
        return b"\xff\x51\x03" + round(60000000 / b).to_bytes(3, "big")
    if song:                                          # les changements de tempo, rangés avec les notes (avant elles)
        last_tick = events[-1][0]
        metas = [(round(_quarters(song, s0) * ppq), tempo_meta(b)) for s0, b in song[1:]]
        events = sorted(events + [m for m in metas if m[0] <= last_tick], key=lambda e: (e[0], e[1][0] != 0xFF))
    body, last = b"\x00" + tempo_meta(song[0][1] if song else bpm), 0
    for tick, msg in events:
        body += vlq(tick - last) + msg
        last = tick
    body += b"\x00\xff\x2f\x00"
    os.makedirs(os.path.dirname(target), exist_ok=True)
    tmp = target + ".part"
    with open(tmp, "wb") as f:
        f.write(b"MThd" + (6).to_bytes(4, "big") + (0).to_bytes(2, "big") + (1).to_bytes(2, "big") + ppq.to_bytes(2, "big")
                + b"MTrk" + len(body).to_bytes(4, "big") + body)
    os.replace(tmp, target)
    return notes


def write_atomic(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f)
    os.replace(tmp, path)


RELEASED = ".engine-take-released.json"


def files_of(track):
    return [f for seg in track["segments"] for f in seg["files"]]


def write_released(root, files):
    """Les fichiers de capture dont golem n'a PLUS besoin (copiés, déplacés, assemblés, ou écartés exprès) : le veilleur
    les retire de la session d'Ardour, qui les ferme — sous Windows un fichier ouvert ne s'efface pas, et ailleurs un
    fichier déplacé garde sa place sur le disque tant qu'il est ouvert. Ajoutés à une liste que le veilleur n'a pas
    encore lue (deux prises rapprochées). Une piste en ERREUR n'y est jamais : ses fichiers bruts restent la seule copie."""
    if not files:
        return
    path = os.path.join(root, "presets", RELEASED)
    old = []
    with contextlib.suppress(OSError, ValueError, AttributeError):
        with open(path, encoding="utf-8") as f:
            old = list(json.load(f).get("files") or [])
    write_atomic(path, {"files": old + [f for f in files if f not in old]})


def finalize(manifest_path, ffmpeg=None):
    with open(manifest_path, encoding="utf-8") as f:
        man = json.load(f)
    root, rel, error, done, released = man["root"], man["file"], "", [], []
    # LE RENDU D'UNE DÉMO (l'écoute sans jouer) : un seul fichier, là où le bridge l'attend, dit dans .preview.json
    preview = man.get("preview") if isinstance(man.get("preview"), dict) else None
    flat = man.get("mode") == "mix" or bool(preview)   # un fichier à plat, pas un dossier
    missing = False
    ffmpeg = ffmpeg or find_ffmpeg()
    try:
        tracks = [dict(t, segments=sorted((s for s in t.get("segments") or [] if s.get("files")),
                                          key=lambda s: int(s.get("pos") or 0))) for t in man.get("tracks") or []]
        # l'ORIGINE de la prise : le premier échantillon enregistré, toutes pistes confondues
        origin = min((int(s.get("pos") or 0) for t in tracks for s in t["segments"]), default=0)
        for t in tracks:
            target = os.path.join(root, rel) if flat else os.path.join(root, rel, t["name"] + ".wav")
            if preview:
                target = preview["out"]
            if (flat and not preview and t["name"] != "Mix") or not t["segments"]:
                released += files_of(t)                  # une prise « mix » ne garde que le Mix : le reste est écarté exprès
                continue
            if t.get("midi"):                            # le clavier d'une lane : un fichier MIDI, s'il a joué une note
                with contextlib.suppress(OSError, ValueError, IndexError):
                    if not flat and write_midi(t["segments"], origin, man.get("sample_rate") or 48000, t.get("bpm"),
                                               os.path.join(root, rel, t["name"] + ".mid"), tempo=man.get("tempo")):
                        done.append(t["name"])
                    released += files_of(t)              # écrit, ou sans note : la source du moteur ne sert plus
                continue
            # UN RENDU est relu par le bridge avec le module `wave` de Python (reamp, banc CPU, démos) : il lit le PCM, pas
            # le flottant qu'écrit le moteur (« unknown extended format », trouvé au rack le 2026-11-17 sur un reamp) —
            # un rendu sort donc en PCM 24 bits ; une prise garde le format du moteur
            try:
                assemble(t["segments"], origin, target, ffmpeg, codec="pcm_s24le" if preview else None)
            except FfmpegMissing:
                missing = True                           # les AUTRES pistes (un simple déplacement) passent quand même
                continue
            done.append(t["name"])
            released += files_of(t)
        if missing:
            error = f"the take could not be assembled: {FFMPEG_MISSING}"
        elif not done:
            error = "nothing was recorded"
    except Exception as e:                       # jamais muet : l'écran le dira
        error = f"the take could not be assembled: {e}"[:300]
    with contextlib.suppress(OSError):
        write_released(root, released)
    if preview:
        st = {"seq": preview.get("seq") or 0, "scene": preview.get("scene") or "", "done": True, "wav": preview["out"] if done else ""}
        if error:
            st["error"] = error
        if isinstance(preview.get("extra"), dict):        # ce que le veilleur a mesuré pendant le rendu (le banc CPU)
            st.update(preview["extra"])
        write_atomic(os.path.join(root, "presets", ".preview.json"), st)
        return done, error
    write_atomic(os.path.join(root, "presets", ".perf.json"),
                 {"recording": False, "file": rel if done else "", "started_at": man.get("started_at") or "", "error": error,
                  # l'instant du premier échantillon, à la ms, calculé par le veilleur (docs/recording-timecode.md)
                  **({"started_epoch_ms": man["started_epoch_ms"]} if man.get("started_epoch_ms") else {})})
    return done, error


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    names, err = finalize(sys.argv[1])
    print(f"take: {len(names)} file(s) {names}" + (f" — {err}" if err else ""))
    sys.exit(1 if err else 0)
