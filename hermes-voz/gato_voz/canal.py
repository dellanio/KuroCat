"""Uma conversa com o Hermes pelo canal voz-hermes (contrato v1), disparada pela palavra de ativação.

Fluxo half-duplex (evita o gato ouvir a própria voz):
  ouvir (VAD local) → turn.end → esperar resposta + fim do áudio → janela de continuação → ...
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any, Callable, Protocol

import websockets

from .audio import rms
from .config import Config
from .kuro import Kuro

log = logging.getLogger("gato_voz")

CHUNK_S = 0.1


class Player(Protocol):
    def play(self, pcm16_24k: bytes) -> None: ...
    def clear(self) -> None: ...
    @property
    def busy(self) -> bool: ...


def decode_mp3(data: bytes) -> bytes:
    """MP3 (motor chain) → PCM16 mono 24 kHz."""
    import miniaudio

    snd = miniaudio.decode(data, output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1, sample_rate=24000)
    return snd.samples.tobytes()


class Conversation:
    def __init__(self, cfg: Config, mic_queue: asyncio.Queue[bytes], player: Player, kuro: Kuro,
                 connect: Callable[..., Any] | None = None) -> None:
        self.cfg = cfg
        self.mic = mic_queue
        self.player = player
        self.kuro = kuro
        self._connect = connect or (lambda url: websockets.connect(url, max_size=None))
        self.turns_sent = 0
        self.turns_done = 0
        self.reply = ""
        self._done = asyncio.Event()
        self._ready = asyncio.Event()
        self._pending_fmt = "pcm16_24k"
        self.transcripts: list[str] = []
        self.replies: list[str] = []

    # ---------- recepção ----------
    async def _receiver(self, ws) -> None:
        async for raw in ws:
            if isinstance(raw, (bytes, bytearray)):
                if not raw:
                    continue
                pcm = bytes(raw) if self._pending_fmt == "pcm16_24k" else decode_mp3(bytes(raw))
                self.player.play(pcm)
                continue
            m = json.loads(raw)
            t = m.get("type")
            if t == "ready":
                log.info("canal pronto: %s", {k: v for k, v in m.items() if k != "type"})
                self._ready.set()
            elif t == "audio":
                self._pending_fmt = m.get("format", "pcm16_24k")
            elif t == "user.text":
                txt = m.get("text", "").strip()
                if txt:
                    self.transcripts.append(txt)
                    log.info("você: %s", txt)
                    await self.kuro.status("thinking", f"“{txt[:120]}”")
            elif t == "tool":
                await self.kuro.status("working", "Consultando o Hermes…", tool=m.get("label"))
            elif t == "reply.delta":
                self.reply += m.get("text", "")
            elif t == "reply.done":
                txt = (m.get("text") or self.reply).strip()
                self.reply = ""
                if txt:
                    self.replies.append(txt)
                    log.info("hermes: %s", txt)
                    await self.kuro.bubble(txt, ttl_ms=min(30000, 4000 + 60 * len(txt)))
            elif t == "state":
                v, turn = m.get("value"), int(m.get("turn", 0) or 0)
                if v == "speaking":
                    await self.kuro.action("happy")
                elif v in ("idle", "error") and turn >= 1:
                    self.turns_done = max(self.turns_done, turn)
                    if v == "error":
                        await self.kuro.status("error", "Ops, a voz falhou.")
                    self._done.set()
            elif t == "error":
                log.warning("erro do canal: %s", m)
                await self.kuro.status("error", str(m.get("message", "erro no canal"))[:120])

    # ---------- envio ----------
    async def _listen_turn(self, ws, wait_speech_s: float, backlog: list[bytes]) -> bool:
        """Envia o áudio de um turno. Retorna False se ninguém falou."""
        speech = False
        loud = 0
        silent_s = 0.0
        started = time.monotonic()
        spoke_at = 0.0
        pace = CHUNK_S / 1.25  # backlog em ritmo de fala (rajadas são descartadas)

        async def next_chunk() -> bytes:
            if backlog:
                await asyncio.sleep(pace)
                return backlog.pop(0)
            return await self.mic.get()

        while True:
            try:
                chunk = await asyncio.wait_for(next_chunk(), timeout=2)
            except asyncio.TimeoutError:
                continue
            await ws.send(chunk)
            level = rms(chunk)
            if level >= self.cfg.vad_rms:
                loud += 1
                silent_s = 0.0
                if loud >= 2 and not speech:
                    speech, spoke_at = True, time.monotonic()
                    await self.kuro.status("waiting", "Ouvindo…", ttl_ms=30000)
            else:
                loud = 0
                silent_s += CHUNK_S
            now = time.monotonic()
            if not speech and now - started > wait_speech_s:
                return False
            if speech and (silent_s >= self.cfg.silence_end_s or now - spoke_at > self.cfg.max_turn_s):
                await ws.send(json.dumps({"type": "turn.end"}))
                self.turns_sent += 1
                return True

    async def _wait_reply(self) -> None:
        self._done.clear()
        deadline = time.monotonic() + self.cfg.reply_timeout_s
        while self.turns_done < self.turns_sent and time.monotonic() < deadline:
            try:
                await asyncio.wait_for(self._done.wait(), timeout=1)
            except asyncio.TimeoutError:
                pass
            self._done.clear()
        while self.player.busy:  # deixa terminar de falar antes de reabrir o microfone
            await asyncio.sleep(0.1)
        _drain(self.mic)

    async def run(self) -> None:
        await self.kuro.action("wake", sound=True)
        await self.kuro.status("waiting", "Miau? Pode falar.", ttl_ms=30000)
        backlog: list[bytes] = []
        collecting = True

        async def collect():  # guarda o que for dito enquanto o canal abre
            while collecting:
                backlog.append(await self.mic.get())

        collector = asyncio.create_task(collect())
        try:
            async with self._connect(self.cfg.voz_url) as ws:
                hello = {"type": "hello", "client": "kurocat-gato-voz"}
                if self.cfg.voz_engine:
                    hello["engine"] = self.cfg.voz_engine
                await ws.send(json.dumps(hello))
                rx = asyncio.create_task(self._receiver(ws))
                try:
                    await asyncio.wait_for(self._ready.wait(), timeout=45)
                finally:
                    collecting = False
                    collector.cancel()
                wait = self.cfg.no_speech_s
                while True:
                    spoke = await self._listen_turn(ws, wait, backlog)
                    backlog = []
                    if not spoke:
                        break
                    await self._wait_reply()
                    if rx.done():
                        break
                    wait = self.cfg.followup_s
                    await self.kuro.status("waiting", "Mais alguma coisa?", ttl_ms=int(wait * 1000))
                rx.cancel()
        except Exception as e:  # canal fora do ar, timeout etc.
            log.warning("conversa encerrada com erro: %r", e)
            await self.kuro.status("error", "Não consegui falar com o Hermes.", ttl_ms=6000)
        finally:
            collecting = False
            collector.cancel()
        await self.kuro.status("idle")
        await self.kuro.action("sleep")


def _drain(q: asyncio.Queue) -> None:
    while not q.empty():
        q.get_nowait()
