"""Palavras de ativação ("Pixú") e de desativação ("Tchau") com Vosk em modo gramática.

A gramática restrita faz o reconhecedor escolher entre poucas palavras ou `[unk]`: leve na CPU (roda
sempre) e offline. Só vale palavra que existe no vocabulário do modelo `small-pt`; "pixu" não existe,
então "Pixú" é reconhecido pelas formas em que o modelo o ouve: "pi chu" e "pixel"
(medido com `scripts/sondar_vocabulario.py`). Iscas parecidas entram na gramática para fala comum
não virar ativação; exigimos confiança mínima em todas as palavras da frase.
"""
from __future__ import annotations

import json
import unicodedata
from pathlib import Path

SAMPLE_RATE = 16000


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFKD", text.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = "".join(c if c.isalnum() or c.isspace() else " " for c in t)
    return " ".join(t.split())


# Formas em que "Pixú" chega no vocabulário do Vosk.
WAKE_PHRASES = ("pi chu", "pixel")
# Iscas: fala parecida cai nelas em vez de ativar.
WAKE_DECOYS = ("bicho", "bichos", "que", "bicha", "pico", "pisa", "pista", "peixe", "chuchu", "chuva", "fichas",
               "isso", "piche", "lixo", "nicho", "rico", "chuto", "puxa", "chá", "o", "ei", "oi")

# "Tchau" chega como "chau" no Vosk; na transcrição do canal, como "tchau"/"xau"/"chau".
BYE_WORDS = ("tchau", "xau", "chau", "tiau", "tchauzinho")
BYE_LOCAL = ("chau",)
BYE_DECOYS = ("sal", "já", "chá", "chão", "só", "tá", "sou", "vou", "show", "chove", "achou", "olha", "então",
              "não", "sim", "obrigado", "tá bom", "pi chu", "pixel")


def _find(words: list[dict], phrase: str) -> int:
    toks = [w.get("word", "") for w in words]
    pw = phrase.split()
    for i in range(len(toks) - len(pw) + 1):
        if toks[i:i + len(pw)] == pw:
            return i
    return -1


def is_wake(result: dict, phrases: tuple[str, ...], min_conf: float) -> bool:
    """Ativa se uma frase de ativação aparece no resultado com confiança (pode vir seguida de comando).

    Frase de uma palavra só ("bicho", "pixel") precisa abrir a fala (logo depois de uma pausa) e ter
    confiança alta, para "o bicho subiu" no meio de uma conversa não ativar.
    """
    words = [w for w in (result.get("result") or []) if w.get("word") != "[unk]"]
    for ph in phrases:
        i = _find(words, ph)
        if i < 0:
            continue
        n = len(ph.split())
        seg = words[i:i + n]
        conf = min(w.get("conf", 0.0) for w in seg)
        if n == 1:
            # aceita "ei/oi" antes ("Ei, Pixú")
            lead_ok = i == 0 or (i == 1 and words[0].get("word") in ("ei", "oi"))
            if lead_ok and conf >= min_conf:
                return True
        elif conf >= min_conf * 0.8:  # duas palavras curtas ("pi chu") vêm com confiança menor cada
            return True
    return False


def is_bye_text(text: str, words: tuple[str, ...] = BYE_WORDS) -> bool:
    """Transcrição do canal pede para encerrar? Só se a fala for curta ou terminar com a palavra.

    "Tchau!", "tchau Pixú", "ok, tchau" encerram; "como se diz tchau em inglês" não.
    """
    toks = normalize(text).split()
    if not toks:
        return False
    hits = [i for i, t in enumerate(toks) if t in words]
    if not hits:
        return False
    return len(toks) <= 4 or hits[-1] >= len(toks) - 2


def is_bye_local(result: dict, min_conf: float) -> bool:
    """Vosk local: a fala é só "tchau" (aceita "tchau tchau" e "tchau pixú")."""
    words = [w for w in (result.get("result") or []) if w.get("word") != "[unk]"]
    if not words or words[0].get("word") not in BYE_LOCAL or words[0].get("conf", 0.0) < min_conf:
        return False
    rest = " ".join(w.get("word", "") for w in words[1:])
    return rest in ("", "chau", *WAKE_PHRASES)


class _Grammar:
    _model = None

    def __init__(self, model_dir: Path, grammar: list[str]) -> None:
        from vosk import KaldiRecognizer, Model, SetLogLevel

        SetLogLevel(-1)
        if not Path(model_dir).exists():
            raise FileNotFoundError(f"modelo Vosk ausente: {model_dir} (rode scripts/baixar_modelo.py)")
        if _Grammar._model is None or _Grammar._model[0] != str(model_dir):
            _Grammar._model = (str(model_dir), Model(str(model_dir)))
        self._rec = KaldiRecognizer(_Grammar._model[1], SAMPLE_RATE, json.dumps([*grammar, "[unk]"], ensure_ascii=False))
        self._rec.SetWords(True)
        self.last: dict = {}

    def reset(self) -> None:
        self._rec.Reset()


class WakeDetector(_Grammar):
    def __init__(self, model_dir: Path, phrases: tuple[str, ...], min_conf: float) -> None:
        super().__init__(model_dir, [*phrases, *WAKE_DECOYS])
        self._phrases = phrases
        self._min_conf = min_conf

    def feed(self, pcm16: bytes) -> bool:
        """Alimenta PCM16 mono 16 kHz; True quando a frase foi reconhecida."""
        if self._rec.AcceptWaveform(pcm16):
            self.last = json.loads(self._rec.Result())
            return is_wake(self.last, self._phrases, self._min_conf)
        return False

    def flush(self) -> bool:
        self.last = json.loads(self._rec.FinalResult())
        return is_wake(self.last, self._phrases, self._min_conf)


class ByeDetector(_Grammar):
    """Reserva local da desativação: a transcrição do canal é o caminho principal."""

    def __init__(self, model_dir: Path, min_conf: float) -> None:
        super().__init__(model_dir, [*BYE_LOCAL, *BYE_DECOYS])
        self._min_conf = min_conf

    def feed(self, pcm16: bytes) -> bool:
        if self._rec.AcceptWaveform(pcm16):
            self.last = json.loads(self._rec.Result())
            return is_bye_local(self.last, self._min_conf)
        return False

    def flush(self) -> bool:
        self.last = json.loads(self._rec.FinalResult())
        return is_bye_local(self.last, self._min_conf)
