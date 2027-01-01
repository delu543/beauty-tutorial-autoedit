"""Editable presentation is an allowlist, never a patch to the quality policy."""

import math
from copy import deepcopy

from .paths import require

KINDS = ("tutorial", "talk", "course")
LOCAL = {
    "shots": {"push"},
    "cues": {"subtitle_scale", "subtitle_y"},
    "steps": {"chapter_seconds"},
    "layers": {"mist_opacity", "notes"},
}
RANGES = {
    "subtitle_scale": (0.85, 1.2),
    "subtitle_y": (0.68, 0.91),
    "mist_opacity": (0.10, 0.55),
    "chapter_seconds": (1.5, 6),
    "push": (-0.04, 0.04),
}


def validate(values, scope=None):
    require(isinstance(values, dict), "Expected a style adjustment object")
    for key, val in values.items():
        if scope:
            require(key in LOCAL[scope], f"Unsupported {scope} adjustment: {key}")
        if key == "hero":
            ok = type(val) is bool
        elif key == "notes":
            ok = val in ("minimal", "standard", "detailed")
        else:
            require(key in RANGES, "Protected or unknown style setting: " + key)
            lo, hi = RANGES[key]
            ok = (
                type(val) in (int, float)
                and math.isfinite(val)
                and (lo <= val <= hi or (key in ("mist_opacity", "chapter_seconds") and val == 0))
            )
        require(ok, "Outside style range: " + key)
    return values


def resolve(base, preferences, doc, canvas):
    kind = doc.get("kind", "tutorial")
    require(kind in KINDS, "Choose tutorial, talk or course")
    choices = {}
    for scope in ("all", kind):
        choices.update(preferences.get(scope, {}))
    values = validate(
        {
            **{k: v for k, v in choices.items() if k in (*RANGES, "hero", "notes")},
            **validate(doc.get("style_overrides", {})),
        }
    )
    s = deepcopy(base)
    typ = s["type"]
    typ["subtitle"] = round(typ["subtitle"] * values.get("subtitle_scale", 1))
    default_y = 0.786 if canvas.vertical else typ["subtitle_cy"] / 1080
    typ["subtitle_cy"] = round(
        canvas.height
        / 2
        * min(0.84 if canvas.vertical else 0.91, values.get("subtitle_y", default_y))
    )
    if "mist_opacity" in values:
        s["marks"]["mist_opacity"] = values["mist_opacity"]
    if "chapter_seconds" in values:
        s["motion"]["chapter_seconds"] = values["chapter_seconds"]
    s["delivery"]["fps"] = canvas.fps
    return s, values, choices


def apply(d, values):
    for group in LOCAL:
        for item in d.get(group, []):
            local = validate(item.get("style_overrides", {}), group)
            if group == "shots":
                requested = local.get("push", values.get("push") if "src" in item else None)
                if requested is not None:
                    item["push"] = requested
            if group == "steps":
                t = local.get("chapter_seconds", values.get("chapter_seconds"))
                if t is not None:
                    item["duration"] = t
            if group == "layers":
                for key in local:
                    require(
                        (key == "mist_opacity" and item["kind"] == "mist")
                        or (key == "notes" and item["kind"] == "note"),
                        "Style and marker type differ",
                    )
    if values.get("hero") is False:
        d.pop("hero", None)
    elif values.get("hero") and "hero" not in d:
        d["hero"] = {"duration": min(1.5, d["shots"][0].get("duration", 1.5)), "kicker": "妆容笔记"}
    d["steps"] = [x for x in d.get("steps", []) if x.get("duration", 1) != 0]
    keep = []
    for x in d.get("layers", []):
        v = {**values, **x.get("style_overrides", {})}
        if x["kind"] == "mist" and v.get("mist_opacity") == 0:
            continue
        if x["kind"] == "note":
            # Keep essential caveats even when decoration and extra tips are suppressed.
            level = v.get("notes", "standard")
            if not x.get("essential") and (
                level == "minimal" or (x.get("extra") and level != "detailed")
            ):
                continue
        keep.append(x)
    d["layers"] = keep
