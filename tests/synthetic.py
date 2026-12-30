"""Procedural calibration charts and non-musical test tones only."""

import numpy as np
from PIL import Image, ImageDraw
from scipy.io import wavfile

from engine.paths import RATE, cmd


def generate(directory):
    folder = directory / "inputs"
    v = folder / "scene.mp4"
    graph = (
        "testsrc2=duration=4.4:size=1280x720:rate=25,"
        "drawbox=x=0:y=0:w=iw:h=ih:color=0x493936@0.87:t=fill,"
        "drawbox=x=446:y=316:w=30:h=30:color=0xfff6ec:t=fill:enable='lt(t,1.6)',"
        "drawbox=x=804:y=316:w=30:h=30:color=0xfff6ec:t=fill:enable='lt(t,1.6)',"
        "drawbox=x=484:y=331:w=30:h=30:color=0xfff6ec:t=fill:enable='gte(t,1.6)',"
        "drawbox=x=817:y=316:w=30:h=30:color=0xfff6ec:t=fill:enable='gte(t,1.6)'"
    )
    cmd(
        "ffmpeg",
        "-v",
        "error",
        "-n",
        "-f",
        "lavfi",
        "-i",
        graph,
        "-c:v",
        "libx264",
        "-threads",
        "2",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        "18",
        "-color_primaries",
        "bt709",
        "-colorspace",
        "bt709",
        "-color_trc",
        "bt709",
        v,
    )
    t = np.arange(8 * RATE) / RATE
    voice = 0.16 * np.sin(2 * np.pi * 342 * t) * (0.62 + 0.38 * np.cos(2 * np.pi * 3.5 * t))
    for edge in [0, 3.2, 8]:
        voice *= np.clip((abs(t - edge) - 0.04) / 0.08, 0, 1)
    bed = 0.03 * np.sin(2 * np.pi * 182 * t)
    for name, y in [("voice", voice), ("tone", bed)]:
        wavfile.write(folder / (name + ".wav"), RATE, np.column_stack((y, y)).astype("float32"))
    table = Image.new("RGB", (900, 900), "#272222")
    draw = ImageDraw.Draw(table)
    for j in range(3):
        for i in range(3):
            x, y = 90 + 240 * i, 90 + 240 * j
            draw.rectangle(
                (x, y, x + 235, y + 235),
                fill=(251 - 18 * j, 198 - 12 * j + 10 * i, 176 - 17 * j - 5 * i),
            )
    table.save(folder / "grid.png")
