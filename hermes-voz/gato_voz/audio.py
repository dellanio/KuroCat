"""Microfone (16 kHz PCM16) e alto-falante (24 kHz PCM16) com sounddevice."""
from __future__ import annotations

import asyncio
import threading
import time

import numpy as np

IN_RATE = 16000
OUT_RATE = 24000
BLOCK = 1600  # 100 ms


def rms(pcm16: bytes) -> float:
    if not pcm16:
        return 0.0
    a = np.frombuffer(pcm16, dtype=np.int16).astype(np.float32)
    return float(np.sqrt(np.mean(a * a)))


class Mic:
    """Entrega blocos de 100 ms numa asyncio.Queue."""

    def __init__(self, loop: asyncio.AbstractEventLoop, device: str | None = None) -> None:
        import sounddevice as sd

        self.queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=600)
        self._loop = loop

        def cb(indata, frames, t, status):  # thread do PortAudio
            data = bytes(indata)
            loop.call_soon_threadsafe(self._put, data)

        self._stream = sd.RawInputStream(samplerate=IN_RATE, blocksize=BLOCK, channels=1, dtype="int16",
                                         device=device, callback=cb)

    def _put(self, data: bytes) -> None:
        if self.queue.full():
            self.queue.get_nowait()
        self.queue.put_nowait(data)

    def start(self) -> None:
        self._stream.start()

    def stop(self) -> None:
        self._stream.stop()
        self._stream.close()

    def drain(self) -> None:
        while not self.queue.empty():
            self.queue.get_nowait()


class JitterBuffer:
    """Fila de PCM16 24 kHz com pré-buffer: só começa a tocar com `prebuffer_ms` guardados (ou no fim
    da resposta), e se esvaziar no meio espera `rebuffer_ms` antes de voltar.

    O motor codex manda o áudio em blocos de 200 ms no ritmo da fala, com travadas de 200-400 ms
    de vez em quando (medido com scripts/ponta_a_ponta.py -v); tocar na hora em que chegam vira
    picotado. Cada buraco aumenta o pré-buffer das próximas respostas em 100 ms (até `max_ms`).
    """

    def __init__(self, prebuffer_ms: float = 400, rebuffer_ms: float = 200, rate: int = OUT_RATE,
                 max_ms: float = 900) -> None:
        self._buf = bytearray()
        self._lock = threading.Lock()
        self._pre = int(rate * prebuffer_ms / 1000) * 2
        self._re = int(rate * rebuffer_ms / 1000) * 2
        self._step = int(rate * 0.1) * 2
        self._max = int(rate * max_ms / 1000) * 2
        self._need = self._pre
        self._playing = False
        self._eos = False
        self.last_out = 0.0
        self.underruns = 0

    def play(self, pcm16: bytes) -> None:
        with self._lock:
            if not self._buf and not self._playing:
                self._need = self._pre  # resposta nova
            self._buf.extend(pcm16)
            self._eos = False

    def end_of_stream(self) -> None:
        with self._lock:
            self._eos = True

    def clear(self) -> None:
        with self._lock:
            self._buf.clear()
            self._playing = False
            self._eos = False

    def pull(self, nbytes: int) -> bytes:
        """Chamado pela thread de áudio: devolve exatamente `nbytes` (silêncio quando segurando)."""
        with self._lock:
            if not self._playing:
                if self._buf and (len(self._buf) >= self._need or self._eos):
                    self._playing = True
                else:
                    return b"\x00" * nbytes
            chunk = bytes(self._buf[:nbytes])
            del self._buf[:nbytes]
            if len(chunk) < nbytes:
                if not self._eos:
                    self.underruns += 1
                    self._pre = min(self._max, self._pre + self._step)
                self._playing = False
                self._need = self._re
            if chunk:
                self.last_out = time.monotonic()
        return chunk + b"\x00" * (nbytes - len(chunk))

    @property
    def pending(self) -> int:
        with self._lock:
            return len(self._buf)


class Speaker:
    """Toca PCM16 24 kHz numa thread com jitter buffer; `busy` enquanto há áudio pendente."""

    def __init__(self, device: str | None = None, prebuffer_ms: float = 400, rebuffer_ms: float = 200) -> None:
        import sounddevice as sd

        self.jb = JitterBuffer(prebuffer_ms, rebuffer_ms)
        self.device_underflows = 0  # o dispositivo pediu áudio e a thread não entregou a tempo

        def cb(outdata, frames, t, status):
            if status.output_underflow:
                self.device_underflows += 1
            outdata[:] = self.jb.pull(frames * 2)

        self._stream = sd.RawOutputStream(samplerate=OUT_RATE, channels=1, dtype="int16", device=device,
                                          blocksize=1200, latency="low", callback=cb)
        self._stream.start()

    def play(self, pcm16_24k: bytes) -> None:
        self.jb.play(pcm16_24k)

    def end_of_stream(self) -> None:
        self.jb.end_of_stream()

    def clear(self) -> None:
        self.jb.clear()

    @property
    def busy(self) -> bool:
        # inclui uma cauda de 300 ms para o eco do alto-falante morrer
        return self.jb.pending > 0 or (time.monotonic() - self.jb.last_out) < 0.3

    def close(self) -> None:
        self._stream.stop()
        self._stream.close()
