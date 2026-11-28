"""Conversa com o Hermes pelo canal voz-hermes (contrato v1), disparada pela palavra de ativação.

- `Link`: uma sessão WebSocket com o canal. Fica **aberta e quente** entre conversas (a abertura do
  motor codex leva ~3 s), é renovada quando envelhece e fechada depois de um tempo sem uso.
- `Conversation`: half-duplex sobre o Link — ouvir (VAD local) → turn.end → esperar a resposta e o
  fim do áudio → continuar ouvindo, até a palavra de desativação ("Tchau") ou um silêncio longo.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any, Awaitable, Callable, Protocol

import websockets

from .audio import rms
from .config import Config
from .kuro import Kuro
from .wake import is_bye_text

log = logging.getLogger("gato_voz")

CHUNK_S = 0.1


class Player(Protocol):
    def play(self, pcm16_24k: bytes) -> None: ...
    def end_of_stream(self) -> None: ...
    def clear(self) -> None: ...
    @property
    def busy(self) -> bool: ...


def decode_mp3(data: bytes) -> bytes:
    """MP3 (motor chain) → PCM16 mono 24 kHz."""
    import miniaudio

    snd = miniaudio.decode(data, output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1, sample_rate=24000)
    return snd.samples.tobytes()


def _default_connect(url: str):
    # sem compressão: PCM não comprime e o deflate só gasta CPU/latência
    return websockets.connect(url, max_size=None, ping_interval=20, compression=None)


class Link:
    """Sessão aberta com o canal. Recebe eventos o tempo todo e toca o áudio que chegar."""

    def __init__(self, cfg: Config, player: Player, kuro: Kuro, connect: Callable[..., Any] | None = None) -> None:
        self.cfg = cfg
        self.player = player
        self.kuro = kuro
        self._connect = connect or _default_connect
        self._cm: Any = None
        self.ws: Any = None
        self._rx: asyncio.Task | None = None
        self.ready = asyncio.Event()
        self.closed = False
        self.opened_at = 0.0
        self.last_used = time.monotonic()
        self.max_turn = 0
        self.idle_turn = 0
        self.changed = asyncio.Event()
        self.reply = ""
        self.transcripts: list[str] = []
        self.replies: list[str] = []
        self.bye = False
        self.first_audio_at: float | None = None
        self._pending_fmt = "pcm16_24k"
        self._pending_last = False

    async def open(self, timeout: float = 45) -> float:
        t0 = time.monotonic()
        self._cm = self._connect(self.cfg.voz_url)
        try:
            self.ws = await self._cm.__aenter__()
            hello = {"type": "hello", "client": "kurocat-gato-voz"}
            if self.cfg.voz_engine:
                hello["engine"] = self.cfg.voz_engine
            await self.ws.send(json.dumps(hello))
            self._rx = asyncio.create_task(self._receiver())
            await asyncio.wait_for(self.ready.wait(), timeout=timeout)
        except BaseException:
            await self.close()
            raise
        self.opened_at = time.monotonic()
        ms = (self.opened_at - t0) * 1000
        log.info("canal aberto em %.0f ms", ms)
        return ms

    @property
    def alive(self) -> bool:
        return self.ready.is_set() and not self.closed and self._rx is not None and not self._rx.done()

    async def send(self, data: bytes | str) -> None:
        await self.ws.send(data)

    async def close(self) -> None:
        if self.closed and self._cm is None:
            return
        self.closed = True
        if self._rx:
            self._rx.cancel()
        cm, self._cm = self._cm, None
        try:
            if cm is not None:
                await cm.__aexit__(None, None, None)
        except Exception:  # noqa: BLE001
            pass
        self.changed.set()

    async def _receiver(self) -> None:
        try:
            async for raw in self.ws:
                if isinstance(raw, (bytes, bytearray)):
                    if raw:
                        if self.first_audio_at is None:
                            self.first_audio_at = time.monotonic()
                        pcm = bytes(raw) if self._pending_fmt == "pcm16_24k" else decode_mp3(bytes(raw))
                        self.player.play(pcm)
                    if self._pending_last:
                        self._pending_last = False
                        self.player.end_of_stream()
                    continue
                m = json.loads(raw)
                t = m.get("type")
                turn = int(m.get("turn", 0) or 0)
                self.max_turn = max(self.max_turn, turn)
                if t == "ready":
                    log.debug("canal pronto: %s", {k: v for k, v in m.items() if k != "type"})
                    self.ready.set()
                elif t == "audio":
                    self._pending_fmt = m.get("format", "pcm16_24k")
                    self._pending_last = bool(m.get("last"))
                elif t == "user.text":
                    txt = m.get("text", "").strip()
                    if txt:
                        self.transcripts.append(txt)
                        log.info("você: %s", txt)
                        if is_bye_text(txt, self.cfg.bye_words):
                            self.bye = True
                            log.info("palavra de desativação ouvida")
                        await self.kuro.status("thinking", f"“{txt[:120]}”")
                elif t == "tool":
                    await self.kuro.status("working", "Consultando o Hermes…", tool=m.get("label"))
                elif t == "reply.delta":
                    self.reply += m.get("text", "")
                elif t == "reply.done":
                    txt = (m.get("text") or self.reply).strip()
                    self.reply = ""
                    self.player.end_of_stream()
                    if txt:
                        self.replies.append(txt)
                        log.info("hermes: %s", txt)
                        await self.kuro.bubble(txt, ttl_ms=min(30000, 4000 + 60 * len(txt)))
                elif t == "state":
                    v = m.get("value")
                    if v == "speaking":
                        await self.kuro.action("happy")
                    elif v in ("idle", "error") and turn >= 1:
                        self.idle_turn = max(self.idle_turn, turn)
                        self.player.end_of_stream()
                        if v == "error":
                            await self.kuro.status("error", "Ops, a voz falhou.")
                elif t == "error":
                    log.warning("erro do canal: %s", m)
                    await self.kuro.status("error", str(m.get("message", "erro no canal"))[:120])
                self.changed.set()
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            log.warning("canal caiu: %r", e)
        finally:
            self.closed = True
            self.changed.set()

    async def wait_change(self, timeout: float) -> None:
        self.changed.clear()
        try:
            await asyncio.wait_for(self.changed.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            pass


LinkProvider = Callable[[], Awaitable[Link]]


class Conversation:
    def __init__(self, cfg: Config, mic_queue: asyncio.Queue[bytes], player: Player, kuro: Kuro,
                 get_link: LinkProvider, bye_detector: Any | None = None) -> None:
        self.cfg = cfg
        self.mic = mic_queue
        self.player = player
        self.kuro = kuro
        self.get_link = get_link
        self.bye_detector = bye_detector  # Vosk local procurando "tchau" (reserva da transcrição)
        self.turns_sent = 0
        self.turns_done = 0
        self.ended_by_bye = False
        self.latencies_ms: list[float] = []
        self.link: Link | None = None

    async def _listen_turn(self, link: Link, wait_speech_s: float, backlog: list[bytes]) -> bool:
        """Envia o áudio de um turno. Retorna False se ninguém falou."""
        speech = False
        loud = 0
        silent_s = 0.0
        started = time.monotonic()
        spoke_at = 0.0
        pace = CHUNK_S / 1.25  # backlog em ritmo de fala (rajadas são descartadas pelo servidor)

        async def next_chunk() -> bytes:
            if backlog:
                await asyncio.sleep(pace)
                return backlog.pop(0)
            return await self.mic.get()

        while True:
            try:
                chunk = await asyncio.wait_for(next_chunk(), timeout=2)
            except asyncio.TimeoutError:
                chunk = b""
            if not link.alive:
                raise ConnectionError("canal fechou durante a fala")
            if chunk:
                await link.send(chunk)
                if self.bye_detector is not None and self.bye_detector.feed(chunk):
                    link.bye = True
                    log.info("palavra de desativação ouvida (local)")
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
                await link.send(json.dumps({"type": "turn.end"}))
                self.turns_sent += 1
                # o Vosk só fecha a frase depois de uma pausa: força o resultado agora
                if self.bye_detector is not None and not link.bye and self.bye_detector.flush():
                    link.bye = True
                    log.info("palavra de desativação ouvida (local)")
                return True

    async def _wait_reply(self, link: Link, base_turn: int, t_end: float) -> None:
        """Espera o turno da resposta terminar (state idle com turno novo) e o alto-falante esvaziar."""
        deadline = time.monotonic() + self.cfg.reply_timeout_s
        no_answer = time.monotonic() + self.cfg.no_answer_s
        while time.monotonic() < deadline and not link.closed:
            if link.idle_turn > base_turn:
                break
            if link.max_turn <= base_turn and time.monotonic() > no_answer:
                log.info("o canal não respondeu a este turno (fala não reconhecida?)")
                break
            await link.wait_change(0.5)
        jb = getattr(self.player, "jb", None)
        net0, dev0 = (jb.underruns if jb else 0), getattr(self.player, "device_underflows", 0)
        if link.first_audio_at:
            ms = (link.first_audio_at - t_end) * 1000
            self.latencies_ms.append(ms)
            log.info("resposta chegou %.0f ms depois do fim da sua fala", ms)
        self.player.end_of_stream()
        while self.player.busy:  # deixa terminar de falar antes de reabrir o microfone
            await asyncio.sleep(0.05)
        _drain(self.mic)
        if jb is not None:
            net = jb.underruns - net0
            dev = getattr(self.player, "device_underflows", 0) - dev0
            if net or dev:
                log.info("áudio da resposta: %d pausa(s) esperando a rede, %d falha(s) do dispositivo de saída", net, dev)
        if self.bye_detector is not None:
            self.bye_detector.reset()
        self.turns_done += 1  # microfone reaberto

    async def run(self) -> None:
        await self.kuro.action("wake", sound=True)
        backlog: list[bytes] = []
        collecting = True

        async def collect():  # guarda o que for dito enquanto o canal abre (quando não está quente)
            while collecting:
                backlog.append(await self.mic.get())

        collector = asyncio.create_task(collect())
        try:
            link = await self.get_link()
            self.link = link
            collecting = False
            collector.cancel()
            link.bye = False
            await self.kuro.status("waiting", "Piu? Pode falar.", ttl_ms=30000)
            wait = self.cfg.no_speech_s
            while True:
                base = link.max_turn
                spoke = await self._listen_turn(link, wait, backlog)
                backlog = []
                if not spoke:
                    break
                link.first_audio_at = None
                t_end = time.monotonic() - self.cfg.silence_end_s
                await self._wait_reply(link, base, t_end)
                link.last_used = time.monotonic()
                if link.bye:
                    self.ended_by_bye = True
                    log.info("conversa encerrada por “Tchau”")
                    break
                if link.closed:
                    break
                wait = self.cfg.followup_s
                await self.kuro.status("waiting", "Mais alguma coisa? (diga “Tchau” para encerrar)",
                                       ttl_ms=int(min(wait, 30) * 1000))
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


class LinkKeeper:
    """Mantém um Link quente: abre no início, renova quando velho e fecha após muito tempo sem uso."""

    def __init__(self, cfg: Config, player: Player, kuro: Kuro, connect: Callable[..., Any] | None = None) -> None:
        self.cfg = cfg
        self.player = player
        self.kuro = kuro
        self.connect = connect
        self.link: Link | None = None
        self.in_use = False
        self._lock = asyncio.Lock()
        self.last_activity = time.monotonic()

    async def get(self) -> Link:
        self.last_activity = time.monotonic()
        async with self._lock:
            if self.link is not None and self.link.alive:
                log.info("canal já aberto (quente)")
                return self.link
            if self.link is not None:
                await self.link.close()
            await self.kuro.status("waiting", "Abrindo o canal…", ttl_ms=15000)
            link = Link(self.cfg, self.player, self.kuro, self.connect)
            await link.open()
            self.link = link
            return link

    async def prewarm(self) -> None:
        try:
            await self.get()
        except Exception as e:  # noqa: BLE001
            log.warning("não consegui deixar o canal aberto: %r", e)

    async def tick(self) -> None:
        """Uma rodada de manutenção (o laço `run` chama a cada 5 s)."""
        if self.in_use:
            return
        now = time.monotonic()
        last = max(self.last_activity, self.link.last_used if self.link else 0.0)
        idle = now - last
        if self.link is None or not self.link.alive:
            if self.cfg.warm_idle_s > 0 and idle < self.cfg.warm_idle_s:
                if self.link is not None:
                    log.info("canal caiu; reabrindo")
                await self.prewarm()
            return
        if self.cfg.warm_idle_s <= 0 or idle > self.cfg.warm_idle_s:
            log.info("canal fechado por falta de uso (%.0f min)", idle / 60)
            async with self._lock:
                await self.link.close()
                self.link = None
        elif now - self.link.opened_at > self.cfg.max_session_s:
            log.info("renovando o canal (sessão com %.0f min)", (now - self.link.opened_at) / 60)
            async with self._lock:
                await self.link.close()
                self.link = None
            await self.prewarm()

    async def run(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception as e:  # noqa: BLE001
                log.warning("manutenção do canal falhou: %r", e)
            await asyncio.sleep(5)

    async def close(self) -> None:
        if self.link is not None:
            await self.link.close()
