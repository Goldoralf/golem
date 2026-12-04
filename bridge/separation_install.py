# SPDX-License-Identifier: GPL-3.0-or-later
"""Installer un programme de séparation libre, puis les poids que SON catalogue propose (docs/separation.md §4.3).

Décision du mainteneur (2026-11-30) : le programme est installé par golem en un geste, dans un environnement à lui
(assets/separation/programs/<id>/, hors git et hors sauvegardes) ; ses poids sont ceux que le PROGRAMME publie — golem
affiche sa liste telle qu'il la rend, sans trier ni recommander, et lance le téléchargement du programme lui-même pour
la ligne que l'utilisateur touche. Rien ici ne connaît un programme par son nom : la recette
(config/separation-programs/<id>.json) déclare `install` (paquet pip, variantes) et `models` (les arguments qui listent,
ceux qui téléchargent). Aucun nom de modèle n'est écrit dans le dépôt ni dans un journal du bridge : la sortie des
programmes va dans presets/.separation/install.log, que bridge/diag.py ne lit pas."""
import contextlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time

from . import separation as S
from .golog import get

log = get("separation")

PROG_DIR = os.path.join(S.ENG_DIR, "programs")
INSTALL_LOG = os.path.join(S.WORK_DIR, "install.log")
LIST_TIMEOUT_S = 90
LIST_TTL_S = 3600
PIP_TIMEOUT_S = 3600
DL_TIMEOUT_S = 3600
SPARE_GB = 1.0                   # au-delà de ce que la variante déclare : on ne remplit pas le disque à ras bord

_JOB = {"kind": None, "id": None, "phase": None, "line": "", "pct": None, "error": None, "done": None, "model": None}
_LOCK = threading.Lock()
_CANCEL = threading.Event()
_LIST = {}                       # (chemin du programme, mtime) -> (instant, liste)


class InstallError(S.SeparationError):
    pass


def _system():
    return "windows" if os.name == "nt" else "macos" if sys.platform == "darwin" else "linux"


def recipe(rid):
    for r in S.program_recipes():
        if r.get("id") == rid:
            return r
    raise InstallError("unknown program")


def home(rid):
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", rid or ""):
        raise InstallError("unknown program")
    return os.path.join(PROG_DIR, rid)


def models_dir(rid):
    return os.path.join(home(rid), "models")


def managed_path(r):
    """Où golem a installé le programme de cette recette (rien si absent)."""
    names = (r.get("find") or {}).get("names") or []
    if not names:
        return None
    if not os.path.isfile(os.path.join(home(r["id"]), "complete")):
        return None                              # une installation interrompue ne compte pas
    venv = os.path.join(home(r["id"]), "venv")
    exe = (os.path.join(venv, "Scripts", names[0] + ".exe") if os.name == "nt"
           else os.path.join(venv, "bin", names[0]))
    return exe if os.path.isfile(exe) else None


def _nvidia():
    """Une carte NVIDIA utilisable : nvidia-smi répond. Rien d'autre n'est deviné."""
    if _system() == "macos" or not shutil.which("nvidia-smi"):
        return False
    try:
        return subprocess.run(["nvidia-smi", "-L"], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def variants(r):
    """Les variantes que la recette déclare, celles qui s'appliquent à ce système ; la première est le choix par défaut."""
    sysname, gpu = _system(), None
    out = []
    for v in (r.get("install") or {}).get("variants") or []:
        if v.get("systems") and sysname not in v["systems"]:
            continue
        if v.get("when") == "nvidia":
            gpu = _nvidia() if gpu is None else gpu
            if not gpu:
                continue
        out.append({k: v.get(k) for k in ("id", "label", "size_gb")})
    return out


def _variant(r, vid):
    for v in (r.get("install") or {}).get("variants") or []:
        if v.get("id") == vid:
            return v
    raise InstallError("unknown variant")


def _base_python():
    return getattr(sys, "_base_executable", None) or sys.executable


def _free_gb(path):
    p = path
    while p and not os.path.exists(p):
        p = os.path.dirname(p)
    return shutil.disk_usage(p or "/").free / 1e9


def status(rid=None):
    """L'état du travail en cours (installation du programme ou d'un poids) et, par recette installable, ce qui est là."""
    out = {"job": dict(_JOB), "programs": []}
    for r in S.program_recipes():
        if not r.get("install") and not r.get("models"):
            continue
        if rid and r["id"] != rid:
            continue
        out["programs"].append({"id": r["id"], "name": r.get("name"), "licence": r.get("licence"),
                                "installable": bool(r.get("install")), "lists_models": bool(r.get("models")),
                                "path": managed_path(r), "models_dir": models_dir(r["id"]),
                                "variants": variants(r) if r.get("install") else []})
    return out


def _start(kind, rid, target, model=None):
    with _LOCK:
        if _JOB["phase"] in ("venv", "pip", "check", "download"):
            raise InstallError("something is already being installed — wait for it or cancel it")
        if S._busy(False):
            raise InstallError("golem is busy — try again when nothing is playing or recording")
        _CANCEL.clear()
        _JOB.update(kind=kind, id=rid, phase="starting", line="", pct=None, error=None, done=None, model=model)
    threading.Thread(target=target, daemon=True, name="separation-install").start()
    return {"ok": True}


def cancel():
    _CANCEL.set()
    return {"ok": True}


def _run(argv, timeout, on_line=None):
    """Un processus sans shell, priorité basse, sortie ajoutée à install.log ; la dernière ligne lisible est montrée."""
    os.makedirs(S.WORK_DIR, exist_ok=True)
    env = S._min_env()
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy", "LOCALAPPDATA",
              "APPDATA", "PIP_INDEX_URL", "SSL_CERT_FILE"):
        if k in os.environ:
            env[k] = os.environ[k]
    env["PYTHONUNBUFFERED"] = "1"
    kw = {"stdin": subprocess.DEVNULL, "stdout": subprocess.PIPE, "stderr": subprocess.STDOUT, "env": env,
          "cwd": S.WORK_DIR}
    if os.name == "nt":
        kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | 0x00004000
    else:
        kw["start_new_session"] = True
        kw["preexec_fn"] = lambda: os.nice(19)
    p = subprocess.Popen(argv, **kw)
    # la lecture bloque tant que le processus se tait — pip reste muet des minutes (gros paquet sans barre de
    # progression, « Installing collected packages ») : elle vit dans son propre fil, et la boucle ci-dessous voit
    # Cancel et le délai même pendant ce silence (Cancel restait sans effet, Windows 2026-12-04)
    chunks = queue.Queue()

    def pump():
        rd = p.stdout.read1 if hasattr(p.stdout, "read1") else p.stdout.read
        with contextlib.suppress(OSError, ValueError):
            while True:
                c = rd(4096)
                if not c:
                    break
                chunks.put(c)
        chunks.put(None)

    threading.Thread(target=pump, daemon=True, name="separation-install-out").start()
    t0 = time.monotonic()
    buf = b""
    with open(INSTALL_LOG, "ab") as lf:
        while True:
            if _CANCEL.is_set():
                S._kill_tree(p)
                raise S.Stopped("cancelled")
            if time.monotonic() - t0 > timeout:
                S._kill_tree(p)
                raise InstallError("it took too long and was stopped")
            try:
                chunk = chunks.get(timeout=0.2)
            except queue.Empty:
                continue
            if chunk is None:
                break
            lf.write(chunk)
            buf = (buf + chunk)[-8192:]
            parts = re.split(rb"[\r\n]+", buf)
            last = next((x for x in reversed(parts) if x.strip()), b"")
            line = last.decode("utf-8", "replace").strip()[:160]
            if on_line:
                on_line(line)
    return p.wait()


def install(rid, vid=None):
    """Crée l'environnement du programme et y installe le paquet de la recette (variante choisie ou par défaut)."""
    r = recipe(rid)
    spec = r.get("install") or {}
    if not spec.get("pip"):
        raise InstallError("golem cannot install this program")
    vs = variants(r)
    if not vs:
        raise InstallError("no way to install it on this system")
    vid = vid or vs[0]["id"]
    if vid not in [v["id"] for v in vs]:
        raise InstallError("this variant does not apply to this machine")
    v = _variant(r, vid)
    need = float(v.get("size_gb") or 2) + SPARE_GB
    if _free_gb(PROG_DIR) < need:
        raise InstallError("not enough free disk space: about %.0f GB are needed" % need)

    def job():
        root = home(rid)
        venv = os.path.join(root, "venv")
        try:
            # un venv garde son chemin dans ses scripts : on l'installe sous son nom FINAL, et un fichier « complete »
            # dit qu'il est fini (managed_path ne voit rien tant qu'il manque)
            with contextlib.suppress(OSError):
                os.remove(os.path.join(root, "complete"))
            shutil.rmtree(venv, ignore_errors=True)
            os.makedirs(root, exist_ok=True)
            _JOB.update(phase="venv", line="creating its Python environment")
            if _run([_base_python(), "-m", "venv", venv], 300) != 0:
                raise InstallError("Python could not create an environment for it")
            py = os.path.join(venv, "Scripts", "python.exe") if os.name == "nt" else os.path.join(venv, "bin", "python")
            _JOB.update(phase="pip", line="updating pip")
            _run([py, "-m", "pip", "install", "--upgrade", "pip"], 600, lambda ln: _JOB.update(line=ln))
            # « first » : des paquets installés AVANT, depuis LEUR index seul. Mêler un index CUDA à PyPI par
            # --extra-index-url laisse pip prendre la version la plus haute : le torch CPU de PyPI dès que l'index CUDA
            # retarde (cu128 s'arrête à 2.11, PyPI en est à 2.15 — Windows 2026-12-04). Le paquet principal le
            # trouve ensuite installé et le garde.
            # (seulement là où un index est donné pour ce système : ailleurs PyPI suffit)
            first = v.get("first") or {}
            findex = (first.get("index") or {}).get(_system())
            if first.get("pip") and findex:
                fargv = [py, "-m", "pip", "install", "--progress-bar", "off", *[str(x) for x in first["pip"]],
                         "--index-url", findex]
                _JOB.update(line="downloading — this takes several minutes")
                if _run(fargv, PIP_TIMEOUT_S, lambda ln: _JOB.update(line=ln)) != 0:
                    raise InstallError("the installation failed — its log is presets/.separation/install.log")
            pkgs = spec["pip"] if isinstance(spec["pip"], list) else [spec["pip"]]
            argv = [py, "-m", "pip", "install", "--progress-bar", "off", *[str(x).replace("{variant}", vid) for x in pkgs]]
            extra = (v.get("extra_index") or {}).get(_system())
            if extra:
                argv += ["--extra-index-url", extra]
            _JOB.update(line="downloading — this takes several minutes")
            if _run(argv, PIP_TIMEOUT_S, lambda ln: _JOB.update(line=ln)) != 0:
                raise InstallError("the installation failed — its log is presets/.separation/install.log")
            # « verify » : ce que la variante promet (la carte graphique vue par PyTorch), vérifié avec le Python du
            # venv — sinon la variante NVIDIA s'installe « réussie » et tourne sur le processeur
            verify = v.get("verify") or {}
            if verify.get("python"):
                _JOB.update(phase="check", line="checking that it uses what you chose")
                if _run([py, "-c", str(verify["python"])], 300) != 0:
                    raise InstallError(str(verify.get("error") or "the installed program does not use what you chose"))
            with open(os.path.join(root, "complete"), "w", encoding="utf-8") as f:
                json.dump({"variant": vid, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}, f)
            exe = managed_path(r)
            if not exe:
                raise InstallError("the program is not where its package should put it")
            _JOB.update(phase="check", line="checking that it starts")
            # la LISTE si la recette en a une : elle charge les vrais modules du programme (« --help » passait sur un
            # paquet amputé d'une dépendance, 2026-11-30)
            probe = [a for a in ((r.get("models") or {}).get("list") or ["--help"]) if isinstance(a, str)]
            if _run([exe, *probe], 300) != 0:
                raise InstallError("the program was installed but does not start — see install.log")
        except S.Stopped:
            shutil.rmtree(root + "/venv", ignore_errors=True)
            with contextlib.suppress(OSError):
                os.remove(os.path.join(root, "complete"))
            _JOB.update(phase="cancelled", line="")
            return
        except (InstallError, OSError) as ex:
            with contextlib.suppress(OSError):
                os.remove(os.path.join(root, "complete"))
            _JOB.update(phase="failed", line="",
                        error=str(ex) if isinstance(ex, InstallError) else "the files could not be written")
            log.warning("program install failed (%s)" % type(ex).__name__)
            return
        _JOB.update(phase="done", done=time.time(), line="")
        log.info("separation program installed by golem")

    return _start("program", rid, job)


def uninstall(rid):
    """Retire ce que golem a installé pour ce programme — l'environnement ET les poids téléchargés dans son dossier."""
    if _JOB["phase"] in ("venv", "pip", "check", "download") and _JOB["id"] == rid:
        raise InstallError("it is being installed — cancel first")
    shutil.rmtree(home(rid), ignore_errors=True)
    _LIST.clear()
    return {"ok": True}


# ── le catalogue du programme ───────────────────────────────────────────────────────────────────────────────────────
def _program_for(rid, program=None):
    r = recipe(rid)
    if not r.get("models"):
        raise InstallError("this program publishes no list of models")
    exe = (program or "").strip() or managed_path(r)
    if not exe or not S.program_checks(exe)["ok"]:
        raise InstallError("install the program first")
    return r, exe


def parse_catalogue(doc):
    """Le catalogue tel que le programme le rend, lu SANS rien connaître de lui : toute entrée qui porte un `filename`
    est un modèle ; sa clé est son nom affiché, la clé au-dessus son groupe ; `stems` et `download_files` s'ils y sont.
    L'ordre est celui du programme : golem ne trie pas et ne classe pas."""
    out = []

    def add(key, node, group):
        files = [f for f in (node.get("download_files") or [node["filename"]]) if isinstance(f, str) and f]
        stems = [x for x in (node.get("stems") or []) if isinstance(x, str)]
        out.append({"name": str(key)[:200], "filename": node["filename"], "group": group, "stems": stems[:16],
                    "files": [os.path.basename(f) for f in files][:32]})

    def walk(node, here):
        if isinstance(node, dict):
            for k, v in node.items():
                if isinstance(v, dict) and isinstance(v.get("filename"), str) and v["filename"]:
                    add(k, v, here)
                else:
                    walk(v, str(k))
        elif isinstance(node, list):
            for x in node:
                if isinstance(x, dict) and isinstance(x.get("filename"), str) and x["filename"]:
                    add(x.get("name") or x["filename"], x, here)
                else:
                    walk(x, here)
    walk(doc, None)
    return out


def _json_in(text):
    """La sortie d'un programme peut précéder son JSON de lignes de journal : on prend le premier document entier."""
    for m in re.finditer(r"[\[{]", text):
        try:
            return json.JSONDecoder().raw_decode(text[m.start():])[0]
        except ValueError:
            continue
    raise InstallError("the program's list could not be read")


def catalogue(rid, program=None, mdir=None, fresh=False):
    """{models: [{name, filename, group, stems, files, installed}], models_dir} — la liste DU PROGRAMME, marquée de ce
    qui est déjà dans le dossier des modèles."""
    r, exe = _program_for(rid, program)
    key = (exe, os.path.getmtime(exe))
    hit = _LIST.get(key)
    if hit and not fresh and time.time() - hit[0] < LIST_TTL_S:
        models = hit[1]
    else:
        args = [a for a in (r["models"].get("list") or []) if isinstance(a, str)]
        env = S._min_env()
        try:
            p = subprocess.run([exe, *args], capture_output=True, timeout=LIST_TIMEOUT_S, env=env, cwd=S.WORK_DIR
                               if os.path.isdir(S.WORK_DIR) else None, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            raise InstallError("the program did not give its list within %d s" % LIST_TIMEOUT_S) from None
        except OSError:
            raise InstallError("the program could not be started") from None
        if p.returncode != 0:
            raise InstallError("the program could not give its list (no network?)")
        models = parse_catalogue(_json_in(p.stdout.decode("utf-8", "replace")))
        _LIST[key] = (time.time(), models)
    d = (mdir or "").strip() or models_dir(rid)
    try:
        here = set(os.listdir(d))
    except OSError:
        here = set()
    return {"models_dir": d, "program": exe,
            "models": [dict(m, installed=bool(m["files"]) and all(f in here for f in m["files"])) for m in models]}


def download(rid, filename, program=None, mdir=None):
    """Le téléchargement est fait PAR LE PROGRAMME (ses arguments `models.download`), pour la ligne choisie."""
    r, exe = _program_for(rid, program)
    filename = (filename or "").strip()
    known = {m["filename"] for m in catalogue(rid, program, mdir)["models"]}
    if filename not in known:
        raise InstallError("this model is not in the program's list")
    d = (mdir or "").strip() or models_dir(rid)
    if _free_gb(d) < SPARE_GB:
        raise InstallError("not enough free disk space")
    args = [a for a in (r["models"].get("download") or []) if isinstance(a, str)]
    if "{model}" not in args:
        raise InstallError("golem does not know how this program downloads a model")
    argv = [exe] + [filename if a == "{model}" else d if a == "{models_dir}" else a for a in args]

    def job():
        pct_rx = re.compile(r"(\d{1,3})%")
        try:
            os.makedirs(d, exist_ok=True)
            _JOB.update(phase="download", line="downloading")

            def on_line(ln):
                m = pct_rx.findall(ln)
                _JOB.update(line=ln, pct=int(m[-1]) if m else _JOB["pct"])
            if _run(argv, DL_TIMEOUT_S, on_line) != 0:
                raise InstallError("the download failed — its log is presets/.separation/install.log")
        except S.Stopped:
            _JOB.update(phase="cancelled", line="")
            return
        except (InstallError, OSError) as ex:
            _JOB.update(phase="failed", line="",
                        error=str(ex) if isinstance(ex, InstallError) else "the files could not be written")
            log.warning("model download failed (%s)" % type(ex).__name__)
            return
        _JOB.update(phase="done", done=time.time(), line="", pct=100)

    return _start("model", rid, job, model=filename)


def remove_model(rid, filename, program=None, mdir=None):
    """Efface les fichiers de CE modèle dans le dossier des modèles — ceux que la liste du programme lui attribue."""
    d = (mdir or "").strip() or models_dir(rid)
    for m in catalogue(rid, program, mdir)["models"]:
        if m["filename"] == filename:
            for f in m["files"]:
                with contextlib.suppress(OSError):
                    os.remove(os.path.join(d, os.path.basename(f)))
            return {"ok": True}
    raise InstallError("this model is not in the program's list")
