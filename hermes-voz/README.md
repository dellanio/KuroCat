# gato-voz — "Pixú!" → Hermes

Sidecar do fork que deixa o KuroCat atender comandos de voz:

1. **Ouve sempre, offline**: Vosk (`small-pt`) em modo gramática procura só "Pixú". "pixu" não existe no vocabulário do modelo, então é reconhecido como "pi chu" ou "pixel" (no começo da fala), com iscas parecidas ("bicho", "peixe", "pisa"…) para fala comum não ativar.
2. **Canal quente**: ao iniciar, já abre o canal `voz-hermes` (`ws://127.0.0.1:4850/voz/ws`, contrato v1) e o mantém aberto; fecha após 15 min sem uso e é renovado a cada 25 min. Abrir o motor `codex` leva 3-7 s; quente, a ativação é instantânea.
3. **Ativa**: a calopsita acorda (`/agent/event` do KuroCat em `127.0.0.1:27420`) e mostra "Piu? Pode falar."
4. **Conversa**: transmite o microfone em PCM16 16 kHz (com canal frio, o que você fala enquanto ele abre fica guardado).
5. **Responde** com **jitter buffer**: guarda 400 ms antes de tocar. O áudio do `codex` chega em blocos de 200 ms com travadas de 200-400 ms; sem buffer virava picote. Cada pausa aumenta a folga das próximas respostas em 100 ms (até 900 ms).
6. **Continua até "Tchau!"**: detectado na transcrição do canal e, como reserva, por um Vosk local. Também encerra após 60 s de silêncio.

Funciona em half-duplex: o microfone fica fechado enquanto o gato fala, para ele não ouvir a própria voz.

## Rodar (Windows)

```
cd D:\projetos-pessoal\KuroCat\hermes-voz
uv sync --python 3.12
uv run python scripts/baixar_modelo.py
uv run gato-voz            # -v para log detalhado
uv run gato-voz --teste-kuro          # só anima o gato
uv run gato-voz --listar-dispositivos
```

Rode o `uv run` **dentro desta pasta** (ou com `--project`); fora dela dá `program not found`.

Medições sem microfone: `scripts/bancada_wake.py` (Pixú 29/30, Tchau 24/24), `scripts/medir_latencia.py`, `scripts/ponta_a_ponta.py -v`, `scripts/sondar_vocabulario.py`.

Requisitos: KuroCat aberto (MCP/porta 27420 ligados) e o canal voz-hermes no ar.

## Configuração (`hermes-voz/.env`, sem comentário na mesma linha)

| Variável | Padrão |
|---|---|
| `GATO_VOZ_URL` | `ws://127.0.0.1:4850/voz/ws` |
| `GATO_VOZ_ENGINE` | vazio = motor padrão do canal (`codex`); `chain` = Whisper + Edge |
| `GATO_KURO_URL` | `http://127.0.0.1:27420/agent/event` |
| `GATO_WAKE_MIN_CONF` / `GATO_TCHAU_MIN_CONF` | `0.80` / `0.60` (suba se houver disparo falso) |
| `GATO_TCHAU_LOCAL` | `1` (`0` desliga o Vosk local do "Tchau") |
| `GATO_CANAL_QUENTE_MIN` / `GATO_CANAL_RENOVA_MIN` | `15` / `25` (`0` = abre a cada ativação) |
| `GATO_PREBUFFER_MS` / `GATO_REBUFFER_MS` | `400` / `200` |
| `GATO_VAD_RMS` | `500` (nível de fala do microfone) |
| `GATO_SILENCIO_S` / `GATO_CONTINUACAO_S` | `0.8` / `60` |
| `GATO_MIC` / `GATO_SAIDA` | dispositivo de áudio (nome ou índice) |

## Testes

`uv run --extra dev pytest -q`: regras de Pixú/Tchau, jitter buffer, canal quente e conversas contra um canal falso, sem microfone nem rede.
