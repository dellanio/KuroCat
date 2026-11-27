"""Cliente do endpoint loopback do KuroCat (`POST /agent/event`).

Eventos aceitos pelo app: kind=status|action|bubble (ver src/agentCompanion.ts).
Falhas são silenciosas: o gato fechado não pode derrubar a voz.
"""
from __future__ import annotations

import asyncio
import json
import urllib.request

SOURCE = "Hermes"


class Kuro:
    def __init__(self, url: str) -> None:
        self.url = url

    def _post(self, payload: dict) -> bool:
        payload.setdefault("source", SOURCE)
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(self.url, data=data, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=1.5) as r:
                return 200 <= r.status < 300
        except Exception:
            return False

    async def send(self, **payload) -> bool:
        return await asyncio.to_thread(self._post, payload)

    async def status(self, status: str, text: str | None = None, ttl_ms: int | None = None, **extra) -> bool:
        p = {"kind": "status", "status": status, **extra}
        if text:
            p["text"] = text
        if ttl_ms:
            p["ttlMs"] = ttl_ms
        return await self.send(**p)

    async def action(self, action: str, sound: bool = False) -> bool:
        return await self.send(kind="action", action=action, sound=sound)

    async def bubble(self, text: str, ttl_ms: int = 8000) -> bool:
        return await self.send(kind="bubble", text=text[:280], ttlMs=ttl_ms)
