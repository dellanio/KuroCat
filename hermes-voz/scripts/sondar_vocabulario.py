"""Quais palavras candidatas existem no vocabulário do Vosk e como a palavra de ativação e "Tchau" são ouvidas (troque CANDS e os textos)."""
import asyncio
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(r"D:/projetos-pessoal/KuroCat/hermes-voz")
from vosk import KaldiRecognizer, Model, SetLogLevel  # noqa: E402

CANDS = ["pisco", "pisca", "disco", "risco", "fisco", "cisco", "busco", "francisco", "biscoito", "pisa",
         "piso", "pista", "pico", "tchau", "chau", "xau"]

SetLogLevel(-1)
model = Model(str(ROOT / "models" / "vosk-model-small-pt-0.3"))
# palavras fora do vocabulário aparecem como aviso "Ignoring word missing in vocabulary" do Vosk


async def synth(text, voice, mp3):
    import edge_tts
    await edge_tts.Communicate(text, voice).save(str(mp3))


def pcm(mp3):
    return subprocess.run(["ffmpeg", "-v", "error", "-i", str(mp3), "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                          capture_output=True, check=True).stdout


async def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for text in ["Pisco!", "Pisco, que horas são?", "Tchau!", "Tchau, Pisco."]:
        for v in ["pt-BR-AntonioNeural", "pt-BR-FranciscaNeural"]:
            mp3 = out / f"{abs(hash(text + v)) % 10**8}.mp3"
            if not mp3.exists():
                await synth(text, v, mp3)
            data = b"\x00" * 16000 + pcm(mp3) + b"\x00" * 32000
            # 1) livre (sem gramática): o que o modelo entende
            r = KaldiRecognizer(model, 16000)
            r.AcceptWaveform(data)
            free = json.loads(r.FinalResult()).get("text")
            # 2) gramática com todas as candidatas
            g = KaldiRecognizer(model, 16000, json.dumps([*CANDS, "[unk]"]))
            g.SetWords(True)
            g.AcceptWaveform(data)
            gr = json.loads(g.FinalResult())
            print(f"{text!r:24} {v.split('-')[2]:9} livre={free!r:30} gram={[(w['word'], round(w['conf'], 2)) for w in gr.get('result', [])]}")


asyncio.run(main())
