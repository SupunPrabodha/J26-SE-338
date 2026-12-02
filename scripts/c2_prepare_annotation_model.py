"""Download pinned public model files only; never send application text."""

import hashlib
import json
import urllib.request
from pathlib import Path

MODEL = "MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli"
REVISION = "0a71e92a985b6e1ad1828cf67ce9c459639c1dca"
WEIGHT_SIZE = 427997022
WEIGHT_SHA256 = "91b323ccf247ec1e3b5925d566230bae7c52de8147e6062b42e250089a3fc80b"
FILES = (
    "config.json",
    "model.safetensors",
    "tokenizer.json",
    "tokenizer_config.json",
    "special_tokens_map.json",
    "sentencepiece.bpe.model",
)


def main():
    folder = Path(".local/c2-annotation-model")
    folder.mkdir(parents=True, exist_ok=True)
    hashes = {}
    for name in FILES:
        target = folder / name
        if name == "model.safetensors" and target.exists() and target.stat().st_size < WEIGHT_SIZE:
            target.rename(folder / (name + ".partial"))
        if not target.exists():
            temporary = folder / (name + ".partial")
            start = temporary.stat().st_size if temporary.exists() else 0
            request = urllib.request.Request(
                f"https://huggingface.co/{MODEL}/resolve/{REVISION}/{name}",
                headers={"Range": f"bytes={start}-"} if start else {},
            )
            # Append only a validated HTTP 206 at the exact requested offset.
            with (
                urllib.request.urlopen(request, timeout=90) as source,
            ):
                if start and (
                    source.status != 206
                    or source.headers.get("Content-Range")
                    != f"bytes {start}-{WEIGHT_SIZE - 1}/{WEIGHT_SIZE}"
                ):
                    raise RuntimeError("Server did not provide a valid byte-range continuation")
                with temporary.open("ab" if start else "wb") as output:
                    while chunk := source.read(1024 * 1024):
                        output.write(chunk)
            if name == "model.safetensors" and temporary.stat().st_size != WEIGHT_SIZE:
                raise RuntimeError("Incomplete model retained as partial; rerun to resume")
            temporary.rename(target)
        hashes[name] = hashlib.sha256(target.read_bytes()).hexdigest()
        if name == "model.safetensors" and hashes[name] != WEIGHT_SHA256:
            raise RuntimeError("Publisher model SHA-256 mismatch; preserve file for investigation")
        print(name, target.stat().st_size, hashes[name], flush=True)
    (folder / "provenance.json").write_text(
        json.dumps(
            {"model_id": MODEL, "revision": REVISION, "sha256": hashes, "license": "MIT"}, indent=2
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
