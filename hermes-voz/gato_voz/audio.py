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


class Speaker:
    """Fila de PCM16 24 kHz tocada numa thread; `busy` enquanto há áudio pendente."""

    def __init__(self, device: str | None = None) -> None:
        import sounddevice as sd

        self._buf = bytearray()
        self._lock = threading.Lock()
        self._last_out = 0.0

        def cb(outdata, frames, t, status):
            need = frames * 2
            with self._lock:
                chunk = bytes(self._buf[:need])
                del self._buf[:need]
            if chunk:
                self._last_out = time.monotonic()
            outdata[: len(chunk)] = chunk
            if len(chunk) < need:
                outdata[len(chunk):] = b"\x00" * (need - len(chunk))

        self._stream = sd.RawOutputStream(samplerate=OUT_RATE, channels=1, dtype="int16", device=device,
                                          blocksize=1200, callback=cb)
        self._stream.start()

    def play(self, pcm16_24k: bytes) -> None:
        with self._lock:
            self._buf.extend(pcm16_24k)

    def clear(self) -> None:
        with self._lock:
            self._buf.clear()

    @property
    def busy(self) -> bool:
        with self._lock:
            pending = len(self._buf)
        # inclui uma cauda de 300 ms para o eco do alto-falante morrer
        return pending > 0 or (time.monotonic() - self._last_out) < 0.3

    def close(self) -> None:
        self._stream.stop()
        self._stream.close()
