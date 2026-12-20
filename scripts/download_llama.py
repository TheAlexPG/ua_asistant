"""Download + extract llama.cpp Windows CUDA 12.4 build (b13368)."""
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "runtime" / "llama.cpp"
ZIP = DEST / "llama-b13368-bin-win-cuda-12.4-x64.zip"
URL = ("https://github.com/ggml-org/llama.cpp/releases/download/"
       "b13368/llama-b13368-bin-win-cuda-12.4-x64.zip")


def main() -> int:
    if (DEST / "llama-server.exe").exists():
        print("llama-server.exe already present")
        return 0
    DEST.mkdir(parents=True, exist_ok=True)
    subprocess.run(["curl.exe", "-L", "--retry", "3", "-o", str(ZIP), URL], check=True)
    with zipfile.ZipFile(ZIP) as z:
        z.extractall(DEST)
    ZIP.unlink(missing_ok=True)
    print("llama.cpp installed to", DEST)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
