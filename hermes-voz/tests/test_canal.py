"""Testes sem microfone, sem rede e sem KuroCat."""
import asyncio
import json

import numpy as np

from gato_voz.audio import JitterBuffer
from gato_voz.canal import Conversation, LinkKeeper
from gato_voz.config import Config
from gato_voz.wake import WAKE_PHRASES, is_bye_local, is_bye_text, is_wake


def _w(*pairs):
    return {"result": [{"word": w, "conf": c} for w, c in pairs]}


# ---------- palavras ----------
def test_pixu_ativa_nas_formas_que_o_vosk_ouve():
    assert is_wake(_w(("pi", 0.93), ("chu", 0.93)), WAKE_PHRASES, 0.8)
    assert is_wake(_w(("pixel", 0.98)), WAKE_PHRASES, 0.8)
    assert is_wake(_w(("oi", 1.0), ("pi", 0.94), ("chu", 0.94), ("[unk]", 0.7)), WAKE_PHRASES, 0.8)
    assert is_wake(_w(("ei", 0.6), ("pixel", 0.85)), WAKE_PHRASES, 0.8)


def test_pixu_rejeita_baixa_confianca_e_palavra_no_meio():
    assert not is_wake(_w(("pixel", 0.5)), WAKE_PHRASES, 0.8)
    assert not is_wake(_w(("pi", 0.4), ("chu", 0.5)), WAKE_PHRASES, 0.8)
    assert not is_wake(_w(("isso", 0.9), ("pixel", 0.95)), WAKE_PHRASES, 0.8)  # "isso é um pixel"
    assert not is_wake(_w(("bicho", 0.95)), WAKE_PHRASES, 0.8)
    assert not is_wake({"text": ""}, WAKE_PHRASES, 0.8)


def test_tchau_na_transcricao():
    for t in ("Tchau!", "tchau, Pixú", "Ok, tchau.", "Tchau tchau", "xau", "Valeu, obrigado, tchau!"):
        assert is_bye_text(t), t
    for t in ("Como se diz tchau em inglês e em francês?", "Que horas são?", ""):
        assert not is_bye_text(t), t


def test_tchau_local():
    assert is_bye_local(_w(("chau", 0.9)), 0.6)
    assert is_bye_local(_w(("chau", 0.9), ("pi", 0.6), ("chu", 0.6)), 0.6)
    assert not is_bye_local(_w(("chau", 0.4)), 0.6)
    assert not is_bye_local(_w(("sal", 0.9)), 0.6)
    assert not is_bye_local(_w(("chau", 0.9), ("show", 0.9)), 0.6)


# ---------- jitter buffer ----------
def test_jitter_buffer_segura_ate_o_prebuffer_e_rebufferiza():
    jb = JitterBuffer(prebuffer_ms=100, rebuffer_ms=50, rate=1000)  # 100 B = 50 amostras; contas fáceis
    jb.play(b"\x01\x00" * 40)  # 80 B < 200 B de pré-buffer
    assert jb.pull(20) == b"\x00" * 20 and jb.pending == 80  # ainda segurando
    jb.play(b"\x01\x00" * 70)  # 220 B
    assert jb.pull(20) == b"\x01\x00" * 10  # tocando
    while jb.pending >= 20:
        jb.pull(20)
    out = jb.pull(20)  # esvaziou no meio: buraco conta como underrun
    assert jb.underruns == 1 and out.endswith(b"\x00\x00")
    jb.play(b"\x02\x00" * 30)  # 60 B < 100 B de re-buffer
    assert jb.pull(20) == b"\x00" * 20
    jb.end_of_stream()  # fim da resposta: toca o que tiver
    assert jb.pull(20) == b"\x02\x00" * 10


# ---------- canal falso ----------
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

    def end_of_stream(self):
        pass

    def clear(self):
        pass

    @property
    def busy(self):
        return False


class FakeWS:
    """Imita o canal voz-hermes: ready no hello; resposta após turn.end."""

    opened = 0

    def __init__(self, said=("que horas são",)):
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.sent_audio = 0
        self.turn = 0
        self.hello = None
        self.said = list(said)
        FakeWS.opened += 1

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        await self.inbox.put(None)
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
            said = self.said[min(t - 1, len(self.said) - 1)]
            for ev in (
                {"type": "user.text", "text": said, "turn": t},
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
        m = await self.inbox.get()
        if m is None:
            raise StopAsyncIteration
        return m


def _chunk(level):
    return (np.ones(1600) * level).astype(np.int16).tobytes()


def _speech(mic, n_turns):
    for _ in range(n_turns):
        for lvl in [3000] * 8 + [0] * 5:
            mic.put_nowait(_chunk(lvl))


async def _talk(cfg, keeper, mic, player, kuro, turns=1):
    conv = Conversation(cfg, mic, player, kuro, keeper.get)

    async def feeder():  # fala de novo depois de cada resposta (o microfone é esvaziado nela); senão silêncio
        spoken = 1
        while True:
            await asyncio.sleep(0.05)
            if spoken < turns and conv.turns_done == spoken:
                spoken += 1
                _speech(mic, 1)
            mic.put_nowait(_chunk(0))

    f = asyncio.create_task(feeder())
    await asyncio.wait_for(conv.run(), timeout=10)
    f.cancel()
    return conv


def test_conversa_um_turno_e_encerra_sem_continuacao():
    async def scenario():
        cfg = Config(no_speech_s=0.5, followup_s=0.4, silence_end_s=0.3)
        mic: asyncio.Queue = asyncio.Queue()
        _speech(mic, 1)
        ws = FakeWS()
        player, kuro = FakePlayer(), FakeKuro()
        keeper = LinkKeeper(cfg, player, kuro, connect=lambda url: ws)
        conv = await _talk(cfg, keeper, mic, player, kuro)
        await keeper.close()
        return conv, ws, player, kuro

    conv, ws, player, kuro = asyncio.run(scenario())
    assert ws.hello["client"] == "kurocat-gato-voz"
    assert conv.turns_sent == 1 and conv.turns_done == 1
    assert conv.link.transcripts == ["que horas são"]
    assert conv.link.replies == ["São dez horas."]
    assert len(player.audio) == 4800
    kinds = [e[0:2] for e in kuro.events]
    assert ("action", "wake") in kinds and ("bubble", "São dez horas.") in kinds
    assert kinds[-1] == ("action", "sleep")
    assert len(conv.latencies_ms) == 1


def test_tchau_encerra_e_canal_continua_quente_para_a_proxima():
    async def scenario():
        FakeWS.opened = 0
        cfg = Config(no_speech_s=0.5, followup_s=3, silence_end_s=0.3)
        mic: asyncio.Queue = asyncio.Queue()
        player, kuro = FakePlayer(), FakeKuro()
        keeper = LinkKeeper(cfg, player, kuro, connect=lambda url: FakeWS(said=("que horas são", "Tchau!")))
        _speech(mic, 1)
        c1 = await _talk(cfg, keeper, mic, player, kuro, turns=2)
        _speech(mic, 1)
        c2 = await _talk(cfg, keeper, mic, player, kuro)  # segunda ativação: reaproveita o canal
        await keeper.close()
        return c1, c2

    c1, c2 = asyncio.run(scenario())
    assert c1.ended_by_bye and c1.turns_sent == 2  # não esperou o silêncio de 3 s
    assert FakeWS.opened == 1
    assert c2.link is c1.link


def test_keeper_fecha_por_falta_de_uso_e_reabre_quando_cai():
    async def scenario():
        FakeWS.opened = 0
        cfg = Config(warm_idle_s=60)
        keeper = LinkKeeper(cfg, FakePlayer(), FakeKuro(), connect=lambda url: FakeWS())
        await keeper.tick()  # abre de cara (pré-aquecimento)
        assert keeper.link and keeper.link.alive and FakeWS.opened == 1
        await keeper.link.close()  # caiu
        await keeper.tick()
        assert keeper.link.alive and FakeWS.opened == 2
        keeper.last_activity -= 120
        keeper.link.last_used -= 120
        await keeper.tick()  # 2 min sem uso > 1 min: fecha
        assert keeper.link is None
        await keeper.tick()  # e não reabre sozinho
        assert keeper.link is None

    asyncio.run(scenario())


def test_canal_fora_do_ar_avisa_o_gato():
    async def scenario():
        cfg = Config(no_speech_s=0.3)

        def boom(url):
            raise ConnectionRefusedError("4850 fechado")

        k = FakeKuro()
        keeper = LinkKeeper(cfg, FakePlayer(), k, connect=boom)
        await Conversation(cfg, asyncio.Queue(), FakePlayer(), k, keeper.get).run()
        return k

    k = asyncio.run(scenario())
    assert ("status", "error", "Não consegui falar com o Hermes.") in k.events
