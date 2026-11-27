# gato-voz — "Ei, gato" → Hermes

Sidecar do fork que deixa o KuroCat atender comandos de voz:

1. **Ouve sempre, offline**: Vosk (modelo `small-pt`, ~31 MB) em modo gramática procura só "ei gato" / "oi gato" / "hey gato".
2. **Ativa**: o gato acorda (`/agent/event` do KuroCat em `127.0.0.1:27420`) e mostra "Miau? Pode falar."
3. **Conversa**: abre o canal `voz-hermes` (`ws://127.0.0.1:4850/voz/ws`, contrato v1) e transmite o microfone em PCM16 16 kHz. O que você fala enquanto o canal abre fica guardado e é enviado em ritmo de fala.
4. **Responde**: toca o áudio do Hermes (PCM 24 kHz do motor `codex`, ou MP3 do motor `chain`) e mostra transcrição/resposta em balões. O gato fica pensando enquanto o Hermes usa ferramentas.
5. **Continua**: depois da resposta, abre uma janela de 8 s para continuar sem repetir "Ei, gato". Em silêncio, volta a dormir.

Funciona em half-duplex: o microfone fica fechado enquanto o gato fala, para ele não ouvir a própria voz.

## Rodar (Windows)

```
cd hermes-voz
uv sync --python 3.12
uv run python scripts/baixar_modelo.py
uv run gato-voz            # -v para log detalhado
uv run gato-voz --teste-kuro          # só anima o gato
uv run gato-voz --listar-dispositivos
```

Requisitos: KuroCat aberto (MCP/porta 27420 ligados) e o canal voz-hermes no ar.

## Configuração (`hermes-voz/.env`, sem comentário na mesma linha)

| Variável | Padrão |
|---|---|
| `GATO_VOZ_URL` | `ws://127.0.0.1:4850/voz/ws` |
| `GATO_VOZ_ENGINE` | vazio = motor padrão do canal (`codex`); `chain` = Whisper + Edge |
| `GATO_KURO_URL` | `http://127.0.0.1:27420/agent/event` |
| `GATO_WAKE_MIN_CONF` | `0.80` (suba se houver disparo falso) |
| `GATO_VAD_RMS` | `500` (nível de fala do microfone) |
| `GATO_SILENCIO_S` / `GATO_CONTINUACAO_S` | `0.9` / `8` |
| `GATO_MIC` / `GATO_SAIDA` | dispositivo de áudio (nome ou índice) |

## Testes

`uv run pytest -q`: cobre a regra da palavra de ativação e uma conversa completa contra um canal falso, sem microfone nem rede.
