"""Baixa o modelo Vosk pequeno de português (~31 MB) para hermes-voz/models/."""
import io
import sys
import urllib.request
import zipfile
from pathlib import Path

URL = "https://alphacephei.com/vosk/models/vosk-model-small-pt-0.3.zip"
DEST = Path(__file__).resolve().parent.parent / "models"


def main() -> int:
    target = DEST / "vosk-model-small-pt-0.3"
    if target.exists():
        print(f"já existe: {target}")
        return 0
    DEST.mkdir(parents=True, exist_ok=True)
    print(f"baixando {URL} …")
    data = urllib.request.urlopen(URL, timeout=120).read()
    zipfile.ZipFile(io.BytesIO(data)).extractall(DEST)
    print(f"ok: {target} ({len(data) / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
