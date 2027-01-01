"""Map the normal-speed edit to a frame-exact output, never stretch speech."""

import math

from .paths import require


def seconds(value):
    require(
        type(value) in (float, int) and math.isfinite(value) and value >= 0, "Invalid timestamp"
    )
    return value


def transition(shot, doc, media):
    speed = shot.get("speed", 1)
    require(type(speed) in (float, int) and not shot.get("reverse"), "Invalid motion")
    if speed == 1:
        return 1
    require(
        "src" in shot and shot.get("role") == "transition" and 1.25 <= speed <= 1.8,
        "Only marked transition footage can run at 1.25–1.8x",
    )
    for mark in [*doc.get("actions", []), *doc["voice"]]:
        if media.get(shot["src"], shot["src"]) == media.get(mark["src"], mark["src"]):
            require(
                mark["start"] >= shot["stop"] or mark["stop"] <= shot["start"],
                "Cannot accelerate a protected gesture or synchronized voice",
            )
    return speed


def map_clocks(doc, fps, media=None):
    # Compute all boundaries once. Original layout times remain in episode.json.
    clock = doc.get("timing", "original")
    require(clock in ("original", "output"), "Unknown event time base")
    cursor = 0
    spans = []
    original = 0.0
    for m in doc["shots"]:
        duration = (
            seconds(m["stop"]) - seconds(m["start"]) if "src" in m else seconds(m["duration"])
        )
        ticks = duration * fps
        speed = transition(m, doc, media or doc.get("media", {}))
        n = round(original + ticks) - round(original) if speed == 1 else round(ticks / speed)
        require(n > 0, "Shot shorter than one output frame")
        spans.append((original, original + ticks, cursor, cursor + n))
        cursor += n
        original += ticks
    if all(abs((b - a) - (d - c)) < 1e-6 for a, b, c, d in spans) or clock == "output":
        return spans

    def remap(t):
        x = seconds(t) * fps
        for a, b, c, d in spans:
            if a - 1e-6 <= x <= b + 1e-6:
                return round((c + (min(b, max(a, x)) - a) * (d - c) / (b - a)) / fps, 9)
        raise ValueError("Event exceeds original timeline")

    for group in ("protect", "layers"):
        for layer in doc.get(group, []):
            layer["span"] = list(map(remap, layer["span"]))
    for group in ("steps", "cards", "voice", "music"):
        for item in doc.get(group, []):
            if group == "music" and "clearance" in item:
                continue
            old = item["at"]
            item["at"] = remap(old)
            if group == "music":
                # Preserve groove; trim only the end. Never synthesize/repeat music.
                tail = min(original / fps, old + item["stop"] - item["start"])
                item["stop"] = item["start"] + remap(tail) - item["at"]
                if "curve" in item:
                    item["curve"] = [
                        [remap(old + x) - item["at"], y]
                        for x, y in item["curve"]
                        if old + x <= tail
                    ]
            if group == "steps" and "duration" in item:
                item["duration"] = remap(min(original / fps, old + item["duration"])) - item["at"]
    for chapter in doc.get("chapters", []):
        chapter["start"] = remap(chapter["start"])
        chapter["end"] = remap(chapter["end"])
    if "hero" in doc:
        doc["hero"]["duration"] = remap(min(original / fps, doc["hero"]["duration"]))
    return spans
