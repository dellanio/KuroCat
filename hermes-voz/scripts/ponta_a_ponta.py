"""Ponta a ponta contra o canal real, sem microfone nem alto-falante: fala sintética entra pelo
`Conversation` de verdade, o áudio da resposta passa pelo `JitterBuffer` consumido em tempo real.

Mede: abertura do canal (fria e quente), fim da fala -> 1º áudio, buracos no alto-falante e o
encerramento por "Tchau".
uso: uv run --extra dev python scripts/ponta_a_ponta.py
"""
from __future__ import annotations

import asyncio
import logging
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from gato_voz.audio import JitterBuffer  # noqa: E402
from gato_voz.canal import Conversation, LinkKeeper  # noqa: E402
from gato_voz.config import load  # noqa: E402
from gato_voz.wake import ByeDetector  # noqa: E402

FIX = ROOT / "tests" / "fixtures"


class SimSpeaker:
    """JitterBuffer puxado por uma thread no ritmo de um alto-falante de 50 ms por bloco."""

    def __init__(self, cfg):
        self.jb = JitterBuffer(cfg.prebuffer_ms, cfg.rebuffer_ms)
        self.stop = False
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        nxt = time.monotonic()
        self.log = []
        while not self.stop:
            u = self.jb.underruns
            self.jb.pull(1200 * 2)
            if self.jb.underruns != u:
                self.log.append(("BURACO", time.monotonic()))
            nxt += 0.05
            time.sleep(max(0, nxt - time.monotonic()))

    def play(self, b):
        self.log.append((len(b), time.monotonic()))
        self.jb.play(b)

    def end_of_stream(self):
        self.jb.end_of_stream()

    def clear(self):
        self.jb.clear()

    @property
    def busy(self):
        return self.jb.pending > 0 or (time.monotonic() - self.jb.last_out) < 0.3


class QuietKuro:
    async def status(self, *a, **k):
        pass

    async def action(self, *a, **k):
        pass

    async def bubble(self, *a, **k):
        pass


async def tts_pcm(text: str) -> bytes:
    import edge_tts

    FIX.mkdir(parents=True, exist_ok=True)
    mp3 = FIX / f"e2e_{abs(hash(text)) % 10**8}.mp3"
    if not mp3.exists():
        await edge_tts.Communicate(text, "pt-BR-AntonioNeural").save(str(mp3))
    return subprocess.run(["ffmpeg", "-v", "error", "-i", str(mp3), "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                          capture_output=True, check=True).stdout


async def conversa(cfg, keeper, spk, falas: list[str]) -> Conversation:
    mic: asyncio.Queue = asyncio.Queue()
    pcms = [await tts_pcm(f) for f in falas]
    conv = Conversation(cfg, mic, spk, QuietKuro(), keeper.get, ByeDetector(cfg.model_dir, cfg.bye_min_conf))

    async def microfone():  # fala, espera a resposta terminar, fala a próxima; silêncio no resto
        silence = b"\x00" * 3200
        for i, pcm in enumerate(pcms):
            while conv.turns_done < i:
                mic.put_nowait(silence)
                await asyncio.sleep(0.1)
            await asyncio.sleep(0.3)
            for j in range(0, len(pcm), 3200):
                mic.put_nowait(pcm[j:j + 3200])
                await asyncio.sleep(0.1)
        while True:
            mic.put_nowait(silence)
            await asyncio.sleep(0.1)

    m = asyncio.create_task(microfone())
    keeper.in_use = True
    t0 = time.monotonic()
    await asyncio.wait_for(conv.run(), timeout=240)
    keeper.in_use = False
    m.cancel()
    print(f"  duração {time.monotonic() - t0:.1f} s; turnos {conv.turns_sent}; encerrada por tchau: {conv.ended_by_bye}")
    print(f"  fim da fala -> 1º áudio (ms): {[round(x) for x in conv.latencies_ms]}")
    print(f"  buracos no alto-falante: {spk.jb.underruns}")
    if "-v" in sys.argv:
        t0 = spk.log[0][1] if spk.log else 0
        prev = t0
        for k, t in spk.log:
            print(f"    {t - t0:7.2f} (+{(t - prev) * 1000:4.0f} ms) {k}")
            prev = t
    spk.log.clear()
    print(f"  transcrições: {conv.link.transcripts[-len(falas):]}")
    return conv


async def main():
    cfg = load()
    cfg.no_speech_s = 6
    cfg.followup_s = 10
    spk = SimSpeaker(cfg)
    keeper = LinkKeeper(cfg, spk, QuietKuro())
    t = time.monotonic()
    await keeper.prewarm()
    print(f"canal frio aberto em {(time.monotonic() - t) * 1000:.0f} ms (no uso real isso acontece ao iniciar)")
    print("conversa 1:")
    await conversa(cfg, keeper, spk, ["Me fala um número de um a dez.", "Me conta em duas frases o que é um eclipse.", "Tchau!"])
    spk.jb.underruns = 0
    t = time.monotonic()
    link = await keeper.get()
    print(f"\nreativação: canal pronto em {(time.monotonic() - t) * 1000:.0f} ms (quente: {link is keeper.link})")
    print("conversa 2:")
    await conversa(cfg, keeper, spk, ["Qual é a capital da França?", "Tchau, Pisco."])
    await keeper.close()
    spk.stop = True


logging.basicConfig(level=logging.WARNING)
asyncio.run(main())
