"""Exercise the actual CPU worker offline on generated cars. No API, uploads or live feeds."""

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "laptop"))
from camera_quality import detection_window
from camera_worker import CameraRun, Frame
from process_clip import crop, jpeg, load_models, passages


REGION = [[.36, .4], [.64, .4], [.64, .68], [.36, .68]]


def draw_car(label, font):
    """A single invented rear view. Keep texture and lighting identical across trials."""
    plate = Image.new("RGB", (390, 92), "#eaeadd")
    draw = ImageDraw.Draw(plate)
    draw.rounded_rectangle((0, 0, 389, 91), radius=6, width=4, outline="#121311")
    draw.text((195, 44), label, anchor="mm", font=font, fill="#141515")
    image = np.full((360, 640, 3), (84, 76, 74), np.uint8)
    paint = (62, 78, 182)

    def rect(x1, y1, x2, y2, color):
        cv2.rectangle(image, (x1, y1), (x2, y2), color, -1)

    def polygon(points, color):
        cv2.fillPoly(image, [np.array(points, dtype=np.int32)], color, lineType=cv2.LINE_AA)

    rect(0, 0, 640, 150, (169, 162, 155))
    rect(0, 100, 640, 168, (57, 97, 71))
    cv2.ellipse(image, (320, 296), (241, 26), 0, 0, 360, (18, 21, 21), -1)
    for x in (133, 449):
        rect(x, 216, x + 58, 296, (22, 26, 25))
    polygon([(116, 249), (112, 148), (144, 125), (185, 50), (231, 37), (412, 37),
             (469, 56), (503, 126), (530, 149), (521, 258), (492, 271), (145, 271)], paint)
    polygon([(156, 126), (191, 59), (223, 48), (413, 48), (458, 60), (488, 126)], (22, 29, 33))
    polygon([(165, 124), (196, 62), (222, 51), (418, 51), (454, 63), (480, 124)], (52, 59, 67))
    polygon([(201, 62), (222, 51), (418, 51), (455, 63), (464, 86), (181, 100)], (71, 78, 82))
    cv2.line(image, (305, 118), (379, 113), (25, 27, 29), 6)
    for x in (123, 498):
        cv2.ellipse(image, (x, 120), (24, 11), 0, 0, 360, paint, -1)
    for x in (116, 420):
        rect(x, 144, x + 100, 183, (42, 38, 83))
        rect(x + 3, 148, x + 96, 179, (39, 29, 179))
        rect(x + 5, 156, x + 94, 165, (170, 175, 213))
    cv2.line(image, (118, 189), (523, 189), (38, 41, 60), 2)
    rect(121, 230, 518, 263, (29, 32, 34))
    rect(181, 248, 478, 264, (75, 80, 80))
    for x in (146, 444):
        rect(x, 234, x + 44, 241, (36, 27, 142))
    for x in (211, 415):
        cv2.line(image, (x, 133), (x, 211), (39, 42, 47), 2)
    cv2.line(image, (211, 211), (415, 211), (39, 42, 47), 2)
    cv2.line(image, (165, 127), (481, 127), (39, 42, 47), 3)
    cv2.ellipse(image, (320, 148), (18, 11), 0, 0, 360, (135, 136, 135), 3)
    rect(240, 164, 400, 206, (25, 31, 36))
    image[168:203, 248:392] = cv2.resize(np.array(plate)[:, :, ::-1], (144, 35), interpolation=cv2.INTER_AREA)
    shading = 30 - np.arange(360)[:, None, None] * .09
    noise = np.random.default_rng(1).normal(0, 6, (360, 640, 1))
    return np.clip(image + shading + noise, 0, 255).astype(np.uint8)


def scene(car, scale, offset):
    image = np.empty((810, 1440, 3), np.uint8)
    image[:405] = (65, 94, 73)
    image[405:] = (78, 76, 72)
    for x in (360, 1080):
        cv2.line(image, (x - 202, 810), (x + 202, 405), (157, 160, 162), 4)
    width = int(1440 * scale) // 2 * 2
    height = (width * 9 // 16) // 2 * 2
    left, top = 720 + offset - width // 2, 421 - height // 2
    image[top:top + height, left:left + width] = cv2.resize(car, (width, height), interpolation=cv2.INTER_AREA)
    return image


def passage(models, frames, focus):
    start = datetime(2026, 2, 10, tzinfo=timezone.utc)
    records = []

    def collect(config, track, digest, at, last):
        metadata = track.metadata("Fictional test", digest)
        ms = metadata["timestamp_ms"]
        assert at == (start + timedelta(milliseconds=ms)).isoformat()
        assert track.best.vehicle == jpeg(frames[ms // 1000])
        records.append(metadata)

    config = dict(source_type="mjpeg", mode="running", sample_hz=1,
                  calibration={"roi": REGION, "focus_detection": focus})
    # Feed identical frames without opening a stream or dropping slow frames.
    with patch.object(CameraRun, "read", lambda self: None):
        run = CameraRun(config, None, None, save_sighting=collect)
    for index, image in enumerate(frames):
        run.infer(models, Frame(index, index * 1000, image, "a" * 64, start + timedelta(seconds=index), monotonic()))
    run.flush()
    return records


def check_passage_gap(models, font):
    # At one sample per second ByteTrack can retain an ID across six empty seconds.
    car = draw_car("TEST042", font)
    blank = np.full((810, 1440, 3), 40, np.uint8)
    with TemporaryDirectory() as work:
        clip = Path(work) / "fictional.mp4"
        writer = cv2.VideoWriter(str(clip), cv2.VideoWriter_fourcc(*"mp4v"), 1, (1440, 810))
        assert writer.isOpened()
        try:
            for second in range(12):
                writer.write(blank if 3 <= second < 9 else scene(car, .67, second % 3 * 10))
        finally:
            writer.release()
        tracks = list(passages(clip, models, stride=1))
        assert len(tracks) == 2 and tracks[0].last_seen_ms < 3000 and tracks[1].start_ms >= 9000


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--alternate", action="store_true", help="Change the labels, distances, font and lane offset")
    parser.add_argument("--font", help="Override the TrueType font path")
    args = parser.parse_args()
    if args.alternate:
        labels = ("SAMPLE31", "SIM004", "PROTO81", "UNIT502", "ALPHA93", "LABX765")
        scales = (.14, .17, .20, .23, .26, .29, .32, .36)
        offsets = (20, 30, 40)
        default_font = "DejaVuSansMono-Bold.ttf"
    else:
        labels = ("TEST042", "DEMO4826", "LAB0846", "MOCK324", "SYN76543", "XTEST77")
        scales = (.10, .13, .16, .19, .22, .25, .28, .30)
        offsets = (-10, 0, 10)
        default_font = "DejaVuSans-Bold.ttf"
    font = ImageFont.truetype(args.font or default_font, 56)
    cv2.setNumThreads(1)
    blank = np.zeros((810, 1440, 3), np.uint8)
    assert crop(blank, (-10, 0, -5, 40)).size == 0
    assert detection_window([[0, 0], [1, 0], [1, 1]], 1440, 810) == (0, 0, 1440, 810)
    assert detection_window([[.9, .9], [1, .9], [1, 1]], 1440, 810) == (720, 405, 1440, 810)
    models = load_models()
    for focus in (False, True):
        assert not passage(models, [blank], focus)
        counts = Counter(passages=0, detected=0, exact=0, wrong_readable=0, correct_readable=0, uncertain=0, extra=0)
        for label in labels:
            car = draw_car(label, font)
            for scale in scales:
                frames = [scene(car, scale, x) for x in offsets]
                records = passage(models, frames, focus)
                counts["passages"] += 1
                if not records:
                    continue
                counts["detected"] += 1
                counts["extra"] += len(records) - 1
                row = records[0]
                correct = row["raw_ocr"] == label
                counts["exact"] += correct
                if row["read_status"] == "readable":
                    counts["correct_readable" if correct else "wrong_readable"] += 1
                else:
                    counts[row["read_status"]] += 1
        print(json.dumps(dict(fictional=True, alternate=args.alternate, focus_detection=focus, **counts)), flush=True)
        assert counts["detected"] and counts["exact"] and not counts["extra"]
    check_passage_gap(models, font)


if __name__ == "__main__":
    main()
