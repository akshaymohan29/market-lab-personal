"""Local inference with the quantized Xenova port of ProsusAI FinBERT."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "data" / "models" / "finbert"
REVISION = "8f269abebfdd9009d7d9b5e96af7e5c6bfe50b20"
FILES = {
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    "onnx/model_quantized.onnx": "56cd19c7068ca5670c326816845bb7d7edda508b68a228697a1460d0e821ce76",
}
# config.json id2label for the pinned model revision.
LABELS = ("positive", "negative", "neutral")


def model_files(download=False):
    paths = []
    for remote, digest in FILES.items():
        path = MODEL / Path(remote).name
        if download and not path.exists():
            MODEL.mkdir(parents=True, exist_ok=True)
            with urlopen(f"https://huggingface.co/Xenova/finbert/resolve/{REVISION}/{remote}", timeout=90) as response:
                data = response.read()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError("Downloaded model failed verification")
            path.write_bytes(data)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Local model failed verification")
        paths.append(path)
    return paths


def infer(texts):
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer

    vocab, model = model_files()
    tokenizer = Tokenizer.from_file(str(vocab))
    tokenizer.enable_truncation(max_length=256)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])
    result = []
    # Quantized activations can depend on the other samples in a batch.
    # Score each distinct headline once, independently of order and repeats.
    for text in texts:
        encoded = tokenizer.encode(text)
        values = {"input_ids": encoded.ids, "attention_mask": encoded.attention_mask,
                  "token_type_ids": encoded.type_ids}
        inputs = {node.name: np.asarray([values[node.name]], dtype=np.int64) for node in session.get_inputs()}
        logits = session.run(None, inputs)[0][0]
        weights = np.exp(logits - logits.max())
        result.append(dict(zip(LABELS, (weights / weights.sum()).tolist(), strict=True)))
    return result


def score(texts):
    """The dashboard's Python may be newer than the wheels provided by ONNX Runtime."""
    unique = list(dict.fromkeys(texts))
    if not unique:
        return {}
    python = ROOT / ".venv" / "news" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    completed = subprocess.run([str(python), "-m", "lab.news_sentiment"], cwd=ROOT,
                               input=json.dumps(unique), capture_output=True, text=True, timeout=90, check=True)
    return dict(zip(unique, json.loads(completed.stdout), strict=True))


if __name__ == "__main__":
    if sys.argv[1:] == ["--download"]:
        model_files(download=True)
        print("FinBERT files verified.")
    else:
        print(json.dumps(infer(json.load(sys.stdin)), allow_nan=False))
