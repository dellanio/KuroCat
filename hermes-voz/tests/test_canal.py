"""Testes sem microfone, sem rede e sem KuroCat."""
import asyncio
import json

import numpy as np

from gato_voz.canal import Conversation
from gato_voz.config import Config
from gato_voz.wake import is_wake

PHRASES = ("ei gato", "hei gato", "oi gato")


def test_is_wake_aceita_frase_com_confianca():
    r = {"text": "ei gato", "result": [{"word": "ei", "conf": 0.6}, {"word": "gato", "conf": 0.95}]}
    assert is_wake(r, PHRASES, 0.8)
    r = {"text": "hei gato [unk]", "result": [{"word": "hei", "conf": 0.4}, {"word": "gato", "conf": 1.0}, {"word": "[unk]", "conf": 0.7}]}
    assert is_wake(r, PHRASES, 0.8)  # ativação seguida de comando


def test_is_wake_rejeita_baixa_confianca_e_unk():
    assert not is_wake({"text": "ei gato", "result": [{"word": "gato", "conf": 0.4}]}, PHRASES, 0.8)
    assert not is_wake({"text": "[unk]", "result": []}, PHRASES, 0.8)
    assert not is_wake({"text": ""}, PHRASES, 0.8)


class FakeKuro:
    def __init__(self):
        self.events = []

    async def status(self, status, text=None, ttl_ms=None, **extra):
        self.events.append(("status", status, text))

    async def action(self, action, sound=False):
        self.events.append(("action", action))

    async def bubble(self, text, ttl_ms=8000):
        self.events.append(("bubble", text))


class FakePlayer:
    def __init__(self):
        self.audio = bytearray()

    def play(self, b):
        self.audio.extend(b)

    def clear(self):
        pass

    @property
    def busy(self):
        return False


class FakeWS:
    """Imita o canal voz-hermes: ready no hello; resposta após turn.end."""

    def __init__(self):
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.sent_audio = 0
        self.turn = 0
        self.hello = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def send(self, msg):
        if isinstance(msg, bytes):
            self.sent_audio += len(msg)
            return
        m = json.loads(msg)
        if m["type"] == "hello":
            self.hello = m
            await self.inbox.put(json.dumps({"type": "ready", "out": "pcm16_24k"}))
            await self.inbox.put(json.dumps({"type": "state", "value": "idle", "turn": 0}))
        elif m["type"] == "turn.end":
            self.turn += 1
            t = self.turn
            for ev in (
                {"type": "user.text", "text": "que horas são", "turn": t},
                {"type": "state", "value": "speaking", "turn": t},
                {"type": "audio", "format": "pcm16_24k", "turn": t, "seq": 0, "last": True},
            ):
                await self.inbox.put(json.dumps(ev))
            await self.inbox.put(b"\x01\x00" * 2400)
            await self.inbox.put(json.dumps({"type": "reply.done", "text": "São dez horas.", "turn": t}))
            await self.inbox.put(json.dumps({"type": "state", "value": "idle", "turn": t}))

    def __aiter__(self):
        return self

    async def __anext__(self):
        return await self.inbox.get()


def _chunk(level):
    return (np.ones(1600) * level).astype(np.int16).tobytes()


def test_conversa_um_turno_e_encerra_sem_continuacao():
    async def scenario():
        cfg = Config(no_speech_s=0.5, followup_s=0.4, silence_end_s=0.3)
        mic: asyncio.Queue = asyncio.Queue()
        for lvl in [3000] * 8 + [0] * 5:  # fala de 0,8 s e silêncio
            mic.put_nowait(_chunk(lvl))
        ws = FakeWS()

        async def feeder():  # depois só silêncio (ninguém continua a conversa)
            while True:
                await asyncio.sleep(0.05)
                mic.put_nowait(_chunk(0))

        f = asyncio.create_task(feeder())
        conv = Conversation(cfg, mic, FakePlayer(), FakeKuro(), connect=lambda url: ws)
        await asyncio.wait_for(conv.run(), timeout=10)
        f.cancel()
        return conv, ws

    conv, ws = asyncio.run(scenario())
    assert ws.hello["client"] == "kurocat-gato-voz"
    assert conv.turns_sent == 1 and conv.turns_done == 1
    assert conv.transcripts == ["que horas são"]
    assert conv.replies == ["São dez horas."]
    assert len(conv.player.audio) == 4800
    kinds = [e[0:2] for e in conv.kuro.events]
    assert ("action", "wake") in kinds and ("bubble", "São dez horas.") in kinds
    assert kinds[-1] == ("action", "sleep")


def test_canal_fora_do_ar_avisa_o_gato():
    async def scenario():
        cfg = Config(no_speech_s=0.3)

        def boom(url):
            raise ConnectionRefusedError("4850 fechado")

        k = FakeKuro()
        await Conversation(cfg, asyncio.Queue(), FakePlayer(), k, connect=boom).run()
        return k

    k = asyncio.run(scenario())
    assert ("status", "error", "Não consegui falar com o Hermes.") in k.events
