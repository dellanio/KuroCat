"""Uso: uv run gato-voz [--listar-dispositivos] [--teste-kuro]"""
from __future__ import annotations

import argparse
import asyncio
import logging
import time

from . import config
from .kuro import Kuro

log = logging.getLogger("gato_voz")


async def _loop(cfg: config.Config) -> None:
    from .audio import Mic, Speaker
    from .canal import Conversation, LinkKeeper
    from .wake import ByeDetector, WakeDetector

    kuro = Kuro(cfg.kuro_url)
    detector = WakeDetector(cfg.model_dir, cfg.wake_phrases, cfg.wake_min_conf)
    bye = ByeDetector(cfg.model_dir, cfg.bye_min_conf) if cfg.bye_local else None
    loop = asyncio.get_running_loop()
    mic = Mic(loop, cfg.input_device)
    speaker = Speaker(cfg.output_device, cfg.prebuffer_ms, cfg.rebuffer_ms)
    keeper = LinkKeeper(cfg, speaker, kuro)
    keeper_task = asyncio.create_task(keeper.run())  # abre o canal já, para a 1ª resposta não esperar
    mic.start()
    log.info("pronto: diga “Pisco” para começar e “Tchau” para encerrar (canal %s)", cfg.voz_url)
    await kuro.bubble("Diga “Pisco” para falar com o Hermes 🐦 (e “Tchau” para encerrar)", ttl_ms=5000)
    from .audio import rms
    peak, n = 0.0, 0
    try:
        while True:
            chunk = await mic.queue.get()
            peak, n = max(peak, rms(chunk)), n + 1
            if n >= 30:  # a cada 3 s
                log.debug("nível do microfone (pico 3 s): %.0f  (fala precisa passar de %.0f)", peak, cfg.vad_rms)
                peak, n = 0.0, 0
            hit = detector.feed(chunk)
            if detector.last:
                if detector.last.get("text"):
                    log.debug("ouvi: %r %s", detector.last.get("text"),
                              [round(w.get("conf", 0), 2) for w in detector.last.get("result", [])])
                detector.last = {}
            if hit:
                log.info("ativado!")
                keeper.in_use = True
                try:
                    await Conversation(cfg, mic.queue, speaker, kuro, keeper.get, bye).run()
                finally:
                    keeper.in_use = False
                    keeper.last_activity = time.monotonic()
                detector.reset()
                mic.drain()
                log.info("voltando a esperar “Pisco”")
    finally:
        keeper_task.cancel()
        await keeper.close()
        mic.stop()
        speaker.close()


def main() -> None:
    ap = argparse.ArgumentParser(prog="gato-voz")
    ap.add_argument("--listar-dispositivos", action="store_true")
    ap.add_argument("--teste-kuro", action="store_true", help="manda eventos de teste ao KuroCat e sai")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO, format="%(asctime)s %(message)s")
    logging.getLogger("websockets").setLevel(logging.INFO)
    cfg = config.load()
    if a.listar_dispositivos:
        import sounddevice as sd

        print(sd.query_devices())
        return
    if a.teste_kuro:
        async def t():
            k = Kuro(cfg.kuro_url)
            print("wake", await k.action("wake", sound=True))
            print("status", await k.status("waiting", "Piu? Pode falar.", ttl_ms=4000))
        asyncio.run(t())
        return
    try:
        asyncio.run(_loop(cfg))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
