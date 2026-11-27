"""Bancada da palavra de ativação com fala sintética pt-BR (edge-tts), sem microfone.
uso: uv run python scripts/bancada_wake.py
"""
import asyncio
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from gato_voz.config import load  # noqa: E402
from gato_voz.wake import WakeDetector  # noqa: E402

FIX = ROOT / "tests" / "fixtures"
POS = ["Ei, gato.", "Oi, gato!", "Ei gato, que horas são?", "Hey, gato."]
NEG = ["Ei, gente.", "O gato subiu no telhado.", "Vamos almoçar agora.", "Ei, garoto.", "Ei, Google.",
       "Peguei o prato.", "Hoje está calor.", "Abre o navegador para mim."]
VOICES = ["pt-BR-AntonioNeural", "pt-BR-FranciscaNeural"]


async def synth(text, voice, mp3):
    import edge_tts
    await edge_tts.Communicate(text, voice).save(str(mp3))


def to_pcm(mp3) -> bytes:
    return subprocess.run(["ffmpeg", "-v", "error", "-i", str(mp3), "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                          capture_output=True, check=True).stdout


def detect(cfg, pcm) -> tuple[bool, dict]:
    d = WakeDetector(cfg.model_dir, cfg.wake_phrases, cfg.wake_min_conf)
    pad = b"\x00" * 16000  # 0,5 s de silêncio antes/depois
    data = pad + pcm + pad * 2
    for i in range(0, len(data), 3200):
        if d.feed(data[i:i + 3200]):
            return True, d.last
    return d.flush(), d.last


async def main():
    FIX.mkdir(parents=True, exist_ok=True)
    cfg = load()
    ok = 0
    total = 0
    for label, texts, want in (("POS", POS, True), ("NEG", NEG, False)):
        for t in texts:
            for v in VOICES:
                mp3 = FIX / f"{label}_{abs(hash(t)) % 10**8}_{v.split('-')[2]}.mp3"
                if not mp3.exists():
                    await synth(t, v, mp3)
                got, last = detect(cfg, to_pcm(mp3))
                total += 1
                ok += got == want
                conf = [round(w.get("conf", 0), 2) for w in last.get("result", [])]
                print(f"{'OK ' if got == want else 'ERR'} {label} {v.split('-')[2]:9} {t!r:32} -> {last.get('text')!r} {conf}")
    print(f"\n{ok}/{total} corretos")


asyncio.run(main())
