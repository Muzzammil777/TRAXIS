"""Run from repository root with optional original FP32 XML for CPU comparison."""

import gzip, hashlib, sys
import numpy as np, onnxruntime as ort
from pathlib import Path

assert (
    hashlib.sha256(
        Path("edge/app/src/main/assets/plate-0106.bin").read_bytes()
    ).hexdigest()
    == "5eb4f86d7eb2bb6c5c351987f7b5ecc5f399aefcf21706b064812fbe3099a8b3"
)
op = ort.SessionOptions()
op.intra_op_num_threads = 2
op.log_severity_level = 3
s = ort.InferenceSession("edge/app/src/main/assets/plate-0106.bin", op)
nano = ort.InferenceSession("edge/app/src/main/assets/nanodet.bin", op)


def scene(size=1, body=165, blue=True):
    y, x = np.indices((416, 416))
    x = abs(x - 208)
    a = np.where(y < 245, 190, 100)
    a[(x < 165) & (y > 333) & (y < 360)] = 40
    a[(x > 105) & (x < 156) & (y > 263) & (y < 353)] = 25
    a[(x < 162) & (y > 158) & (y < 327)] = body
    a[(x < 111 + (y - 68) * 0.39) & (y >= 68) & (y <= 172)] = body
    a[(x < 103 + (y - 74) * 0.36) & (y >= 75) & (y < 158)] = (
        52 + y[(x < 103 + (y - 74) * 0.36) & (y >= 75) & (y < 158)] // 4
    )
    a[(x > 135) & (x < 185) & (y >= 140) & (y < 160)] = body
    a[(x < 83) & (y > 203) & (y < 253)] = 28
    a[(x < 83) & (y > 203) & (y < 253) & (y % 9 == 0)] = 145
    a[(x >= 86) & (x < 154) & (y > 199) & (y < 231 - x // 12)] = 219
    a[(x < 141) & (y >= 270) & (y <= 309)] = 31
    a[(x < 11) & (y >= 213) & (y < 232)] = 195
    p = (x < 55 * size) & (abs(y - 279) < 17 * size)
    a[p] = 65 if blue else 225
    a[
        p
        & (abs(y - 279) < 12 * size)
        & (x < 50 * size)
        & ((x // size % 14) < 8)
        & ((x // size % 14 < 3) | (abs(y - 279) > 7 * size) | (abs(y - 279) < 2))
    ] = (224 if blue else 35)
    u = np.where(p & blue, 196, 128)
    v = np.where(p & blue, 101, 128)
    return np.stack([a, u, v]).astype("uint8")


def rgb(raw):
    y, u, v = raw.astype("i")
    y = 298 * (y - 16)
    u = u[::2, ::2].repeat(2, 0).repeat(2, 1) - 128
    v = v[::2, ::2].repeat(2, 0).repeat(2, 1) - 128
    return (
        ((np.stack([y + 409 * v, y - 100 * u - 208 * v, y + 516 * u], 2) + 128) >> 8)
        .clip(0, 255)
        .astype("f")
    )


def vehicle(im):
    t = (
        (im - np.array([103.53, 116.28, 123.675], "f"))
        / np.array([57.375, 57.12, 58.395], "f")
    ).transpose(2, 0, 1)[None]
    r = nano.run(None, {"input.1": t})
    # Match the app's highest scoring vehicle before suppression.
    for scores in r[:3]:
        scores[~np.isin(scores.argmax(axis=2), [2, 3, 5, 7])] = 0
    k = np.argmax([v.max() for v in r[:3]])
    st = 8 << k
    p = r[k][0]
    i, c = np.unravel_index(p.argmax(), p.shape)
    d = np.exp(r[k + 3][0, i].reshape(4, 8))
    d = d / d.sum(1, keepdims=True) @ np.arange(8) * st
    box = (
        np.array([i % (416 // st), i // (416 // st)] * 2) * st
        + (st - 1) / 2
        + d * [-1, -1, 1, 1]
    ).clip(0, 416)
    return c, p[i, c], box


def crop(im, box):
    l, t = np.floor(box[:2]).astype(int)
    r, b = np.ceil(box[2:]).astype(int)
    idx = np.arange(300) * 2 + 1
    return im[t + (idx * (b - t) // 600)[:, None], l + (idx * (r - l) // 600), ::-1][
        None
    ].copy()


def plates(a):
    pr, loc, p = s.run(["Result_845", "Result_843", "Result_844"], {"Placeholder": a})
    p = p.reshape(-1, 3)[:, 2]
    i = p.argmax()
    box, var = pr.reshape(2, -1, 4)[:, i]
    wh = box[2:] - box[:2]
    d = loc.reshape(-1, 4)[i] * var
    center = box[:2] + wh * (0.5 + d[:2])
    sz = wh * np.exp(d[2:]) * 0.5
    return p[i], np.r_[center - sz, center + sz]


if __name__ == "__main__":
    ids = ((np.arange(416) - 208) * 1.65 + 208).astype(int).clip(0, 415)
    raw = scene(0.3, 80)[:, ids[:, None], ids]
    fixture = Path("edge/app/src/main/assets/front-yuv.bin")
    payload = raw[0].tobytes() + raw[1:, ::2, ::2].tobytes()
    if not fixture.exists():
        fixture.write_bytes(gzip.compress(payload, mtime=0))
    assert gzip.decompress(fixture.read_bytes()) == payload
    im = rgb(raw)
    c, p, box = vehicle(im)
    a = crop(im, box)
    z, b = plates(a)
    lo = np.floor(box[:2])
    scale = np.ceil(box[2:]) - lo
    print(c, p, box, z, b, np.tile(lo, 2) + np.tile(scale, 2) * b)
    assert c == 7 and abs(p - 0.463902) < 0.0001 and abs(z - 0.736070) < 0.0001
    if len(sys.argv) > 1:
        import openvino as ov

        model = ov.Core().compile_model(
            sys.argv[1], "CPU", {"INFERENCE_PRECISION_HINT": "f32"}
        )
        rows = model([a])[0].reshape(-1, 7)
        top = next(r for r in rows if r[1] == 2)
        print(top)
        np.testing.assert_allclose(top[2:], np.r_[z, b], atol=1e-4)
