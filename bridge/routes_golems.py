# SPDX-License-Identifier: GPL-3.0-or-later
"""Les autres golems du réseau (docs/golems-around.md) — la logique vit dans bridge/golems.py.

  GET  /api/hello                 qui est ce golem ? OUVERTE : identifiant, nom, dédié ou non ; le reste avec un jeton
  GET  /api/golems                la liste (palier admin, comme les gestes : auth.ADMIN_PREFIX)
  POST /api/golems/{add|pair|open|power|forget}
"""
import time

from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

from . import golems

router = APIRouter()
_PW = {"at": 0.0, "v": None}


def _power():
    """power_status lance `systemctl` et `sudo` : pas à chaque question d'un voisin (toutes les 4 s)."""
    from . import machine
    if _PW["v"] is None or time.monotonic() - _PW["at"] > 30:
        _PW.update(at=time.monotonic(), v=machine.power_status())
    return _PW["v"]


@router.get("/api/hello")
def hello(request: Request):
    from . import auth
    pw = _power()
    out = {"golem": True, "id": golems.my_id(), "name": golems.my_name(), "dedicated": pw["dedicated"], "paired": False}
    dev = auth.device_of(request)
    if dev is None:
        return out
    from . import rigstatus
    from .state import state
    cards = state.cards or {}
    active = cards.get("active") or ""
    name = next((c.get("name") for c in cards.get("known") or [] if c.get("id") == active), None) or active
    return {**out, "paired": True, "admin": bool(dev.get("admin")), "preset": state.preset_name, "card": name or None,
            "version": rigstatus.golem_version(), "recording": bool((state.perf or {}).get("recording")),
            "power": pw["available"]}


@router.get("/api/golems")
def golems_list():
    return golems.listing()


@router.post("/api/golems/{action}")
def golems_act(action: str, body: dict = Body(default=None)):
    st, d = golems.act(action, body)
    return d if st == 200 else JSONResponse(d, status_code=st)
