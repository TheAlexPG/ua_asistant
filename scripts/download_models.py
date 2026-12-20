"""Download VOX model weights into models/ (idempotent, resumable via curl -C -).

Sources (all open-weight, local inference only):
- Qwen3-VL-4B GGUF + mmproj (official Qwen repo)
- Parakeet TDT 0.6B uk int8 ONNX (community sherpa-onnx export)
HolosTTS ONNX models auto-download from HF on first use.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

JOBS = [
    ("models/qwen3vl/Qwen3VL-4B-Instruct-Q4_K_M.gguf",
     "https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF/resolve/main/Qwen3VL-4B-Instruct-Q4_K_M.gguf"),
    ("models/qwen3vl/mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf",
     "https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF/resolve/main/mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf"),
    ("models/parakeet-uk-int8/encoder.int8.onnx",
     "https://huggingface.co/byte24/parakeet-tdt-0.6b-v3-uk-int8-sherpa/resolve/main/encoder.int8.onnx"),
    ("models/parakeet-uk-int8/decoder.int8.onnx",
     "https://huggingface.co/byte24/parakeet-tdt-0.6b-v3-uk-int8-sherpa/resolve/main/decoder.int8.onnx"),
    ("models/parakeet-uk-int8/joiner.int8.onnx",
     "https://huggingface.co/byte24/parakeet-tdt-0.6b-v3-uk-int8-sherpa/resolve/main/joiner.int8.onnx"),
    ("models/parakeet-uk-int8/tokens.txt",
     "https://huggingface.co/byte24/parakeet-tdt-0.6b-v3-uk-int8-sherpa/resolve/main/tokens.txt"),
]


def main() -> int:
    for rel, url in JOBS:
        dest = ROOT / rel
        if dest.exists() and dest.stat().st_size > 1024:
            print(f"skip {rel} ({dest.stat().st_size // 1024 // 1024} MB)")
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        print(f"download {rel} ...")
        r = subprocess.run(["curl.exe", "-L", "-C", "-", "--retry", "3",
                            "-o", str(dest), url])
        if r.returncode != 0:
            print(f"FAILED {rel}", file=sys.stderr)
            return r.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
