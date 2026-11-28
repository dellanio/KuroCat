"""Bancada das palavras de ativação ("Pixú") e desativação ("Tchau") com fala sintética pt-BR (edge-tts).
uso: uv run --extra dev python scripts/bancada_wake.py
"""
import asyncio
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from gato_voz.config import load  # noqa: E402
from gato_voz.wake import ByeDetector, WakeDetector  # noqa: E402

FIX = ROOT / "tests" / "fixtures"
WAKE_POS = ["Pixú!", "Pixú.", "Pixú, que horas são?", "Ei, Pixú!", "Oi Pixú, abre o navegador."]
WAKE_NEG = ["O bicho subiu na árvore.", "Vamos almoçar agora.", "Peguei o peixe.", "Isso é um pixel.",
            "Hoje está chovendo.", "Abre o navegador para mim.", "Que bicho é esse?", "Tchau!",
            "Pisa no freio.", "Puxa vida."]
BYE_POS = ["Tchau!", "Tchau.", "Tchau, Pixú.", "Tchau tchau."]
BYE_NEG = ["Já sei.", "Tá bom.", "Obrigado.", "Show de bola.", "Que horas são?", "Chove amanhã?",
           "Não, só isso.", "Achou o arquivo?"]
VOICES = ["pt-BR-AntonioNeural", "pt-BR-FranciscaNeural"]


async def synth(text, voice, mp3):
    import edge_tts
    await edge_tts.Communicate(text, voice).save(str(mp3))


def to_pcm(mp3) -> bytes:
    return subprocess.run(["ffmpeg", "-v", "error", "-i", str(mp3), "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                          capture_output=True, check=True).stdout


def detect(make, pcm) -> tuple[bool, dict]:
    d = make()
    pad = b"\x00" * 16000  # 0,5 s de silêncio antes/depois
    data = pad + pcm + pad * 2
    for i in range(0, len(data), 3200):
        if d.feed(data[i:i + 3200]):
            return True, d.last
    return d.flush(), d.last


async def main():
    FIX.mkdir(parents=True, exist_ok=True)
    cfg = load()
    makers = {
        "ATIVA": lambda: WakeDetector(cfg.model_dir, cfg.wake_phrases, cfg.wake_min_conf),
        "TCHAU": lambda: ByeDetector(cfg.model_dir, cfg.bye_min_conf),
    }
    total = {}
    for kind, pos, neg in (("ATIVA", WAKE_POS, WAKE_NEG), ("TCHAU", BYE_POS, BYE_NEG)):
        ok = n = 0
        for label, texts, want in (("POS", pos, True), ("NEG", neg, False)):
            for t in texts:
                for v in VOICES:
                    mp3 = FIX / f"{label}_{abs(hash(t)) % 10**8}_{v.split('-')[2]}.mp3"
                    if not mp3.exists():
                        await synth(t, v, mp3)
                    got, last = detect(makers[kind], to_pcm(mp3))
                    n += 1
                    ok += got == want
                    conf = [(w.get("word"), round(w.get("conf", 0), 2)) for w in last.get("result", [])]
                    print(f"{'OK ' if got == want else 'ERR'} {kind} {label} {v.split('-')[2][:9]:9} {t!r:32} -> {conf}")
        total[kind] = (ok, n)
    print()
    for k, (ok, n) in total.items():
        print(f"{k}: {ok}/{n} corretos")


asyncio.run(main())
