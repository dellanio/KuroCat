"""Configuração por variáveis de ambiente (ou hermes-voz/.env, sem comentários inline)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


def _f(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


@dataclass
class Config:
    # Palavra de ativação
    model_dir: Path = field(default_factory=lambda: Path(os.environ.get("GATO_VOSK_MODEL", ROOT / "models" / "vosk-model-small-pt-0.3")))
    wake_phrases: tuple[str, ...] = ("ei gato", "hei gato", "oi gato", "hey gato")
    wake_min_conf: float = field(default_factory=lambda: _f("GATO_WAKE_MIN_CONF", 0.80))
    # Canal de voz do Hermes (contrato v1 do voz-hermes)
    voz_url: str = field(default_factory=lambda: os.environ.get("GATO_VOZ_URL", "ws://127.0.0.1:4850/voz/ws"))
    voz_engine: str | None = field(default_factory=lambda: os.environ.get("GATO_VOZ_ENGINE") or None)
    # KuroCat
    kuro_url: str = field(default_factory=lambda: os.environ.get("GATO_KURO_URL", "http://127.0.0.1:27420/agent/event"))
    # Fim de fala local e janela de continuação
    silence_end_s: float = field(default_factory=lambda: _f("GATO_SILENCIO_S", 0.9))
    max_turn_s: float = field(default_factory=lambda: _f("GATO_MAX_TURNO_S", 20))
    no_speech_s: float = field(default_factory=lambda: _f("GATO_SEM_FALA_S", 6))
    followup_s: float = field(default_factory=lambda: _f("GATO_CONTINUACAO_S", 8))
    reply_timeout_s: float = field(default_factory=lambda: _f("GATO_TIMEOUT_RESPOSTA_S", 180))
    vad_rms: float = field(default_factory=lambda: _f("GATO_VAD_RMS", 500))
    input_device: str | None = field(default_factory=lambda: os.environ.get("GATO_MIC") or None)
    output_device: str | None = field(default_factory=lambda: os.environ.get("GATO_SAIDA") or None)


def load() -> Config:
    _load_dotenv()
    return Config()
