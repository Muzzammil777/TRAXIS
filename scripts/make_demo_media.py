"""Generate original fictional camera clips for the Settings walkthrough.

Requires Pillow, FFmpeg and DejaVu Sans. No recordings or network inputs.
"""
from pathlib import Path
import subprocess

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1] / "frontend/src/assets/demo"
SIZE = (640, 360)
VEHICLES = [
    ("north", "DEMO 4826", (217, 216, 186), (56, 75, 79)),
    ("east", "DEMO 4826", (217, 216, 186), (65, 68, 76)),
    ("parking", "DEMO 4828", (67, 119, 165), (61, 79, 76)),
    ("service", "UNREADABLE", (92, 109, 111), (35, 45, 61)),
]


def scene(index, t):
    name, plate, color, sky = VEHICLES[index]
    frame = Image.new("RGB", SIZE, sky)
    draw = ImageDraw.Draw(frame)
    for y in range(175):
        draw.line((0, y, SIZE[0], y), fill=tuple(min(255, c + y // 4) for c in sky))
    draw.rectangle((0, 137, 640, 360), fill="#25363b")
    horizon = 310 + index * 12
    draw.polygon(((horizon - 35, 142), (horizon + 37, 142), (640, 360), (0, 360)), fill="#3c464c")
    for x in range(-25, 640, 76):
        h = 35 + (x * 7 % 68)
        draw.rectangle((x, 134-h, x + 62, 136), fill="#344950" if x % 3 else "#48575a")
        for y in range(142-h, 126, 14):
            draw.rectangle((x + 8, y, x + 19, y + 5), fill="#9ba59b")
    for y in (151, 182, 243, 330):
        thickness = (y - 139) // 10 + 2
        draw.polygon(((horizon-2, y), (horizon+2, y), (horizon+4, y+thickness), (horizon-4, y+thickness)), fill="#b5ae84")
    x = horizon - 20 + (14 + index * 6) * t
    y = 148 + 149*t
    scale = .20 + .96*t
    def box(x0, y0, x1, y1):
        return x + x0 * scale, y + y0 * scale, x + x1 * scale, y + y1 * scale
    draw.ellipse(box(-99, -17, 99, 24), fill="#263136")
    for side in (-1, 1):
        draw.rounded_rectangle(box(side * 67 - 12, -11, side * 67 + 12, 13), radius=5, fill="#171e25")
    draw.polygon([(x + a*scale, y + b*scale) for a,b in [(-65,-42),(-46,-75),(47,-75),(63,-42)]], fill=color)
    draw.polygon([(x + a*scale, y + b*scale) for a,b in [(-53,-45),(-42,-68),(41,-68),(54,-45)]], fill="#344549")
    draw.rounded_rectangle(box(-80, -47, 80, 1), radius=max(4, int(13*scale)), fill=color)
    draw.rounded_rectangle(box(-77, -16, 77, 3), radius=5, fill="#364149")
    for side in (-1, 1):
        draw.rounded_rectangle(box(side * 62 - 10, -36, side * 62 + 10, -26), radius=3, fill="#d35351")
    draw.rectangle(box(-25, -22, 25, -9), fill="#c7cfca" if index != 3 else "#586366")
    if index != 3:
        draw.text((x, y - 15*scale), plate, fill="#182723", anchor="mm",
                  font=ImageFont.truetype("DejaVuSans-Bold.ttf", max(4, int(8*scale))))
    draw.text((18, 18), f"TRAXIS  /  CAMERA {'ABCD'[index]}", fill="#e2eeed",
              font=ImageFont.truetype("DejaVuSans-Bold.ttf", 15))
    draw.text((18, 42), "FICTIONAL REPLAY", fill="#94dfd2", font=ImageFont.truetype("DejaVuSans.ttf", 12))
    return frame


def main():
    ROOT.mkdir(parents=True, exist_ok=True)
    for index, (name, _, _, _) in enumerate(VEHICLES):
        scene(index, .79).save(ROOT / f"{name}.webp", quality=86)
        command = ["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pixel_format", "rgb24",
                   "-video_size", "640x360", "-framerate", "20", "-i", "-", "-an", "-vcodec",
                   "libx264", "-pix_fmt", "yuv420p", "-crf", "26", "-movflags", "+faststart",
                   str(ROOT / f"{name}.mp4")]
        with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
            for position in range(100):
                encoder.stdin.write(scene(index, position / 100).tobytes())
            encoder.stdin.close()
            if encoder.wait():
                raise SystemExit(f"Could not encode {name}")


if __name__ == "__main__":
    main()
