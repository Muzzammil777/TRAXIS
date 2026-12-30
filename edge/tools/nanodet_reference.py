"""Independent CPU reference for the synthetic vehicle check. Run from edge/."""

from pathlib import Path
import hashlib
import time
import gzip
import numpy as np
import onnxruntime as ort

assets = Path("app/src/main/assets")
model = (assets / "nanodet.bin").read_bytes()
assert (
    hashlib.sha256(model).hexdigest()
    == "4b82da9944b88577175ee23a459dce2e26e6e4be573def65b1055dc2d9720186"
)
o = ort.SessionOptions()
o.log_severity_level = 3
o.intra_op_num_threads = 2
s = ort.InferenceSession(model, o, providers=["CPUExecutionProvider"])
y, x = (np.indices((416, 416)) - 208) * 3 + 208
a = np.where(y > 220, 95, 206)
a[(y >= 135) & (y < 210) & (x > 110 - (y - 135) // 2) & (x < 255 + (y - 135))] = 45
a[
    (y >= 143)
    & (y < 193)
    & (x > 118 - (y - 135) // 2)
    & (x < 243 + (y - 135))
    & (abs(x - 180) > 5)
] = 158
a[(y >= 195) & (y < 262) & (x >= 45) & (x < 369)] = 66
a[(y >= 209) & (y < 225) & (x >= 330) & (x < 369)] = 220
a[((x - 208) ** 2 / 175**2 + (y - 283) ** 2 / 13**2) < 1] = 32
for cx in [110, 305]:
    d = (x - cx) ** 2 + (y - 254) ** 2
    a[d < 34**2] = 21
    a[d < 21**2] = 165
    a[d < 7**2] = 64
fixture = assets / "vehicle-y.bin"
raw = a.astype("uint8").tobytes()
if not fixture.exists():
    fixture.write_bytes(gzip.compress(raw, mtime=0))
assert gzip.decompress(fixture.read_bytes()) == raw
b = ((298 * (a - 16) + 128) >> 8).clip(0, 255)
tensor = (
    (b[:, :, None].astype("f") - np.array([103.53, 116.28, 123.675], "f"))
    / np.array([57.375, 57.12, 58.395], "f")
).transpose(2, 0, 1)[None]
for _ in range(3):
    t = time.perf_counter()
    r = s.run(None, {"input.1": tensor})
    print(round(1000 * (time.perf_counter() - t), 2))
for k, st in enumerate([8, 16, 32]):
    p = r[k][0]
    i, c = np.unravel_index(p.argmax(), p.shape)
    d = np.exp(r[k + 3][0, i].reshape(4, 8))
    d = d / d.sum(1, keepdims=True) @ np.arange(8) * st
    print(
        i,
        c,
        p[i, c],
        (
            np.array([i % (416 // st), i // (416 // st)] * 2) * st
            + (st - 1) / 2
            + d * [-1, -1, 1, 1]
        ),
        p[:, 2].max(),
    )
