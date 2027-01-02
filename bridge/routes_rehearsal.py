# SPDX-License-Identifier: GPL-3.0-or-later
"""Routes de la répète (docs/rehearsal.md) — un patch par joueur, la structure, puis la chanson.

Un téléphone ne touche que son joueur (rehearsal.keys_of_device) ; l'écran du golem, une tablette ou un conductor les
touchent tous. Les gestes tournent dans un thread : ils prennent le verrou du rappel et compilent le rig."""
import asyncio
import contextlib

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from . import auth
from . import rehearsal as RH

router = APIRouter()


def _only(request):
    return RH.keys_of_device(auth.device_of(request))


async def _answer(request, fn, *a, key=None):
    """Fait le geste, diffuse l'état, rend la session. `key` = le joueur visé ; absent = un geste de tout le groupe."""
    only = _only(request)
    if only is not None and (key is None or key not in only):
        why = "this is another player's sound" if key else "the structure is edited on the golem's screen"
        return JSONResponse({"error": why}, status_code=403)
    try:
        await asyncio.get_running_loop().run_in_executor(None, fn, *a)
    except RH.Refused as e:
        return JSONResponse({"error": str(e)}, status_code=409)
    await _broadcast()
    return RH.view(only)


async def _broadcast():
    from .state import state
    state.touch()
    with contextlib.suppress(Exception):
        from . import app as _app
        await _app._broadcast()


async def stomp_from_lane(dev, bid, on):
    """Le stomp de la page Mine du téléphone (POST /api/lane/stomp), pendant une répète."""
    key, _, block = bid.partition(".")
    only = RH.keys_of_device(dev)
    if only is not None and key not in only:
        return JSONResponse({"ok": False, "error": "this block is on another musician's lane"}, status_code=403)
    try:
        await asyncio.get_running_loop().run_in_executor(None, RH.set_stomp, key, block, on)
    except RH.Refused as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=409)
    await _broadcast()
    return {"ok": True, "block": bid}


@router.get("/api/rehearsal")
async def get_rehearsal(request: Request):
    return await asyncio.get_running_loop().run_in_executor(None, RH.view, _only(request))


@router.post("/api/rehearsal/start")
async def start(request: Request):
    return await _answer(request, RH.start)


@router.post("/api/rehearsal/discard")
async def discard(request: Request):
    return await _answer(request, RH.discard)


@router.post("/api/rehearsal/player/{key}")
async def player(key: str, body: dict, request: Request):
    """body = {patch: id | null} | {scene: id} | {stomp: bloc, on?} | {foot: true}."""
    b = body or {}
    if "patch" in b:
        return await _answer(request, RH.set_patch, key, b["patch"], key=key)
    if "scene" in b:
        return await _answer(request, RH.set_scene, key, b["scene"], key=key)
    if "stomp" in b:
        return await _answer(request, RH.set_stomp, key, b["stomp"], b.get("on"), key=key)
    if b.get("foot"):
        return await _answer(request, RH.set_foot, key)
    return JSONResponse({"error": "nothing to change"}, status_code=400)


@router.post("/api/rehearsal/section")
async def section(body: dict, request: Request):
    return await _answer(request, RH.edit_section, body or {})


@router.post("/api/rehearsal/listen")
async def listen(body: dict, request: Request):
    return await _answer(request, RH.listen, str((body or {}).get("id") or ""))


@router.post("/api/rehearsal/song")
async def make_song(body: dict, request: Request):
    """« Make it a song » : body {title, kind: cover|original}. Crée un preset ET une chanson ; un nom déjà pris est
    suffixé, jamais remplacé. La session reste ouverte : c'est « Discard » qui la ferme."""
    import os
    from . import config as C
    from . import songs as SG
    from .routes_content import _push_songs_soon, _song_spaces, save_preset
    from .store import _safe_id
    if _only(request) is not None:
        return JSONResponse({"error": "the song is made on the golem's screen"}, status_code=403)
    b = body or {}
    title = str(b.get("title") or "").strip()[:80]
    if not title:
        return JSONResponse({"error": "a song needs a title"}, status_code=400)
    if b.get("kind") not in SG.KINDS:
        return JSONResponse({"error": "say what it is: a cover or an original"}, status_code=400)
    base = _safe_id(title) or "rehearsal"
    sid, n = base, 1
    while sid in ("sandbox-try", "nouveau-preset", "rehearsal-live", "karaoke") or os.path.exists(os.path.join(C.PRESETS_DIR, f"{sid}.json")):
        n += 1
        sid = f"{base}-{n}"
    d = RH.read()
    if d is None:
        return JSONResponse({"error": "no rehearsal is open"}, status_code=409)
    try:
        preset, sections = RH.song_preset(d, title if n == 1 else f"{title} {n}", sid)
    except RH.Refused as e:
        return JSONResponse({"error": str(e)}, status_code=409)
    r = await save_preset(preset)
    if isinstance(r, JSONResponse):
        return r
    try:
        song = SG.create(title, b["kind"], band=_song_spaces()["default_space"], preset=sid, bpm=d.get("bpm"),
                         sheet={"arrangement": {"type": "arrangement", "id": "arr-1", "bypass": False,
                                                "params": {"sections": sections, "sig": {"num": 4, "den": 4}, "count_in": 1}}})
    except ValueError as e:
        with contextlib.suppress(OSError):             # pas de preset orphelin derrière une chanson refusée
            os.remove(os.path.join(C.PRESETS_DIR, f"{sid}.json"))
        return JSONResponse({"error": str(e)}, status_code=400)
    _push_songs_soon()
    return {"ok": True, "preset": sid, "name": preset["name"], "song": song.get("id"), "scenes": len(preset["scenes"])}
