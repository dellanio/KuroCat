"""Detector da palavra de ativação ("Ei, gato") com Vosk em modo gramática.

A gramática restrita faz o reconhecedor escolher entre poucas frases ou `[unk]`,
o que é leve na CPU (roda sempre) e funciona offline. Exigimos confiança mínima
na palavra "gato" para reduzir disparos falsos.
"""
from __future__ import annotations

import json
from pathlib import Path

SAMPLE_RATE = 16000


def normalize(text: str) -> str:
    return " ".join(text.lower().replace(",", " ").split())


def is_wake(result: dict, phrases: tuple[str, ...], min_conf: float) -> bool:
    """Decide a partir do JSON final do Vosk (com SetWords(True))."""
    text = normalize(result.get("text", ""))
    if not text or text not in phrases:
        return False
    words = result.get("result") or []
    gato = [w for w in words if w.get("word") == "gato"]
    if not gato:
        return False
    return min(w.get("conf", 0.0) for w in gato) >= min_conf


class WakeDetector:
    def __init__(self, model_dir: Path, phrases: tuple[str, ...], min_conf: float) -> None:
        from vosk import KaldiRecognizer, Model, SetLogLevel

        SetLogLevel(-1)
        if not Path(model_dir).exists():
            raise FileNotFoundError(f"modelo Vosk ausente: {model_dir} (rode scripts/baixar_modelo.py)")
        self._model = Model(str(model_dir))
        self._phrases = phrases
        self._min_conf = min_conf
        grammar = json.dumps([*phrases, "[unk]"], ensure_ascii=False)
        self._rec = KaldiRecognizer(self._model, SAMPLE_RATE, grammar)
        self._rec.SetWords(True)
        self.last: dict = {}

    def feed(self, pcm16: bytes) -> bool:
        """Alimenta PCM16 mono 16 kHz; True quando a frase foi reconhecida."""
        if self._rec.AcceptWaveform(pcm16):
            self.last = json.loads(self._rec.Result())
            return is_wake(self.last, self._phrases, self._min_conf)
        return False

    def flush(self) -> bool:
        self.last = json.loads(self._rec.FinalResult())
        return is_wake(self.last, self._phrases, self._min_conf)

    def reset(self) -> None:
        self._rec.Reset()
