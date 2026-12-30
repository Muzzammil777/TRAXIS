"""Run from repository root. Compare English CRNN on a fictional 200x64 crop."""

from pathlib import Path
import hashlib
import numpy as np
import onnxruntime as ort

assets = Path("edge/app/src/main/assets")
model = (assets / "crnn-en.bin").read_bytes()
assert (
    hashlib.sha256(model).hexdigest()
    == "94117b4c2652337b3f1aef81b2ec15a74e97973b1c58f743e86380b95b95ffa2"
)
raw = (assets / "test42-gray.bin").read_bytes()
assert (
    hashlib.sha256(raw).hexdigest()
    == "725421f8ba1f5df25423eab1a8af88be4f5275b1c7e0c894dee4161e91f069f9"
)
op = ort.SessionOptions()
op.intra_op_num_threads = 2
session = ort.InferenceSession(model, op, providers=["CPUExecutionProvider"])
# Half-pixel bilinear sampling at precisely 2:1 reduces to the mean of each 2x2 block.
gray = np.frombuffer(raw, np.uint8).reshape(32, 2, 100, 2).mean((1, 3))
x = gray.astype("f") / 127.5 - 1
logits = session.run(["output"], {"input": x[None, None]})[0][:, 0, :]
assert logits.shape == (24, 37)
indices = logits.argmax(1)
y = np.exp(logits - logits.max(1, keepdims=True))
scores = (y / y.sum(1, keepdims=True)).max(1)
keep = (indices != 0) & (indices != np.r_[0, indices[:-1]])
text = "".join(" 0123456789abcdefghijklmnopqrstuvwxyz"[i] for i in indices[keep])
print(text, scores[keep], scores[keep].mean())
assert text == "test42" and abs(scores[keep].mean() - 0.96164674) < 0.0001
