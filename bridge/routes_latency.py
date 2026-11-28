# SPDX-License-Identifier: GPL-3.0-or-later
"""Routes de l'écran guidé « Measure latency » (bridge/latency_check.py). ADMIN (bridge/auth.py) : la séance arrête
le moteur et joue des sons de test sur une sortie de la carte."""
import asyncio

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from . import latency_check as LC

router = APIRouter()


def _err(e):
    return JSONResponse({"error": str(e)}, status_code=409)


@router.get("/api/latency-check")
def latency_status():
    return LC.status()


@router.post("/api/latency-check/start")
async def latency_start():
    try:
        return LC.start()
    except ValueError as e:
        return _err(e)


@router.post("/api/latency-check/level")
async def latency_level(body: dict):
    try:
        return await asyncio.to_thread(LC.level, int(body.get("out") or 0) or 1)
    except ValueError as e:
        return _err(e)


@router.post("/api/latency-check/measure")
async def latency_measure(body: dict):
    try:
        return LC.measure(int(body.get("out") or 0) or 1, int(body.get("in") or 0) or 1, body.get("sizes"))
    except ValueError as e:
        return _err(e)


@router.post("/api/latency-check/finish")
async def latency_finish():
    return LC.finish()
