"""Mede o canal voz-hermes real com fala sintética (sem microfone).

Mostra: tempo de abertura (hello -> ready), tempo de resposta por turno (fim da fala -> 1º áudio)
e a regularidade da chegada do áudio (folgas que, sem buffer, viram "travadas" no alto-falante).

uso: uv run python scripts/medir_latencia.py ["pergunta 1" "pergunta 2" ...]
"""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import time
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from gato_voz.config import load  # noqa: E402

FIX = ROOT / "tests" / "fixtures"


async def tts_pcm(text: str) -> bytes:
    import edge_tts

    FIX.mkdir(parents=True, exist_ok=True)
    mp3 = FIX / f"lat_{abs(hash(text)) % 10**8}.mp3"
    if not mp3.exists():
        await edge_tts.Communicate(text, "pt-BR-AntonioNeural").save(str(mp3))
    return subprocess.run(["ffmpeg", "-v", "error", "-i", str(mp3), "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                          capture_output=True, check=True).stdout


async def main(questions: list[str]) -> None:
    cfg = load()
    t0 = time.monotonic()
    async with websockets.connect(cfg.voz_url, max_size=None) as ws:
        hello = {"type": "hello", "client": "kurocat-gato-voz-bench"}
        if cfg.voz_engine:
            hello["engine"] = cfg.voz_engine
        await ws.send(json.dumps(hello))
        events: asyncio.Queue = asyncio.Queue()

        async def rx():
            async for raw in ws:
                await events.put((time.monotonic(), raw))

        task = asyncio.create_task(rx())
        while True:
            t, raw = await events.get()
            if isinstance(raw, str) and json.loads(raw).get("type") == "ready":
                print(f"abertura (hello -> ready): {(t - t0) * 1000:.0f} ms")
                break
        max_turn = 0
        for q in questions:
            pcm = await tts_pcm(q)
            silence = b"\x00" * 3200
            # fala em tempo real (100 ms por bloco) + 1,2 s de silêncio, como o microfone faria
            for i in range(0, len(pcm), 3200):
                await ws.send(pcm[i:i + 3200])
                await asyncio.sleep(0.1)
            t_end = time.monotonic()
            for _ in range(12):
                await ws.send(silence)
                await asyncio.sleep(0.1)
            await ws.send(json.dumps({"type": "turn.end"}))
            first_audio = None
            arrivals: list[tuple[float, int]] = []
            text_user = reply = ""
            tools = 0
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                try:
                    t, raw = await asyncio.wait_for(events.get(), timeout=deadline - time.monotonic())
                except asyncio.TimeoutError:
                    break
                if isinstance(raw, (bytes, bytearray)):
                    if raw:
                        first_audio = first_audio or t
                        arrivals.append((t, len(raw)))
                    continue
                m = json.loads(raw)
                ty = m.get("type")
                if ty == "user.text":
                    text_user = m.get("text", "")
                elif ty == "tool":
                    tools += 1
                elif ty == "reply.done":
                    reply = m.get("text", "")
                elif ty == "state" and m.get("value") in ("idle", "error") and int(m.get("turn", 0) or 0) > max_turn:
                    max_turn = int(m.get("turn", 0))
                    if m.get("value") == "error":
                        print("  erro no turno")
                    break
            t_done = time.monotonic()
            print(f"\nvocê: {q!r}  (transcrito: {text_user!r}, delegações ao Hermes: {tools})")
            print(f"  hermes: {reply[:120]!r}")
            if first_audio:
                print(f"  fim da fala -> 1º áudio: {(first_audio - t_end) * 1000:.0f} ms   fim da resposta: {(t_done - t_end) * 1000:.0f} ms")
                # simulação do alto-falante sem buffer: cada bloco toca na hora em que chega
                play_until = arrivals[0][0]
                gaps = []
                for t, n in arrivals:
                    if t > play_until + 0.005:
                        gaps.append(t - play_until)
                    play_until = max(play_until, t) + n / 2 / 24000
                tot = sum(n for _, n in arrivals) / 2 / 24000
                # atraso acumulado: chegada real menos o tempo de áudio que já deveria ter chegado
                acc = 0.0
                lags = []
                for t, n in arrivals:
                    lags.append((t - arrivals[0][0]) - acc)
                    acc += n / 2 / 24000
                print("  atraso acumulado (s) a cada ~10 blocos: " + " ".join(f"{x:+.2f}" for x in lags[::10]))
                print(f"  áudio: {tot:.1f} s em {len(arrivals)} blocos; buracos sem buffer: {len(gaps)} "
                      f"(maior {max(gaps, default=0) * 1000:.0f} ms, soma {sum(gaps) * 1000:.0f} ms)")
                for pre in (0.1, 0.2, 0.3, 0.5):
                    play_until = arrivals[0][0] + pre
                    n_gap = 0
                    for t, n in arrivals:
                        if t > play_until + 0.005:
                            n_gap += 1
                        play_until = max(play_until, t) + n / 2 / 24000
                    print(f"    com {int(pre * 1000)} ms de pré-buffer: {n_gap} buracos")
            else:
                print("  sem áudio de resposta")
        task.cancel()


if __name__ == "__main__":
    qs = sys.argv[1:] or ["Oi! Me fala um número de um a dez.", "Agora me diz uma cor."]
    asyncio.run(main(qs))
