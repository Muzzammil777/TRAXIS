"""Generated YUV fixture and independent CPU reference. Run from repository root."""

import gzip
from pathlib import Path
import numpy as np
from plate_reference import scene, rgb, vehicle, plates, crop


def fit(im):
    h, w = im.shape[:2]
    W, H = max(1, int(w * 416 / max(w, h) + 0.5)), max(
        1, int(h * 416 / max(w, h) + 0.5)
    )

    def axis(src, dst):
        t = np.clip(
            ((2 * np.arange(dst) + 1) * src * 128) // dst - 128, 0, 256 * (src - 1)
        )
        return t // 256, np.minimum(src - 1, t // 256 + 1), t % 256

    x0, x1, u = axis(w, W)
    y0, y1, v = axis(h, H)
    a = im.astype("i")[:, x0] * (256 - u[:, None]) + im.astype("i")[:, x1] * u[:, None]
    a = (a[y0] * (256 - v[:, None, None]) + a[y1] * v[:, None, None] + 32768) // 65536
    out = np.zeros((416, 416, 3), "f")
    l = (416 - W) // 2
    t = (416 - H) // 2
    out[t : t + H, l : l + W] = a
    c, p, b = vehicle(out)
    return (
        c,
        p,
        ((b - [l, t, l, t]) * [w / W, h / H, w / W, h / H]).clip(0, [w, h, w, h]),
    )


def frame(k, cy, sz=0.3):
    x = ((np.arange(480) - 240) * k + 208).astype(int).clip(0, 415)
    y = ((np.arange(640) - cy) * k + 208).astype(int).clip(0, 415)
    return scene(sz, 80)[:, y[:, None], x]


if __name__ == "__main__":
    for k, cy in [(1.15, 150), (1, 320)]:
        raw = frame(k, cy)
        im = rgb(raw)
        c, p, b = fit(im)
        print("old centre peak", vehicle(im[112:528, 32:448])[:2], "full", c, p, b)
        if k == 1:
            assert 0.32 < p < 0.35
            continue
        assert c == 7 and abs(p - 0.5233657) < 0.0001
        q, d = plates(crop(im, b))
        lo = np.floor(b[:2])
        hi = np.ceil(b[2:])
        print("tight plate", q, np.tile(lo, 2) + d * np.tile(hi - lo, 2))
        assert abs(q - 0.6681475) < 0.0001
        # Store sensor orientation, including already subsampled U and V.
        payload = b"".join(
            np.rot90(a).tobytes() for a in (raw[0], raw[1, ::2, ::2], raw[2, ::2, ::2])
        )
        fixture = Path("edge/app/src/main/assets/portrait-yuv.bin")
        if not fixture.exists():
            fixture.write_bytes(gzip.compress(payload, mtime=0))
        assert gzip.decompress(fixture.read_bytes()) == payload

    for name, k in [("low", 1), ("wide", 1.65)]:
        raw = frame(k, 320)
        im = rgb(raw)
        c, p, b = fit(im)
        if name == "wide":
            tight, _ = plates(crop(im, b))
            wide, d = plates(crop(im, np.array([0, 0, 480, 640])))
            print("wide retry", p, tight, wide, d * [480, 640, 480, 640])
            assert p > 0.35 and tight < 0.5 and abs(wide - 0.6751889) < 0.0001
        payload = raw[0].tobytes() + raw[1:, ::2, ::2].tobytes()
        fixture = Path("edge/app/src/test/resources/" + name + "-yuv.bin")
        if not fixture.exists():
            fixture.write_bytes(gzip.compress(payload, mtime=0))
        assert gzip.decompress(fixture.read_bytes()) == payload
