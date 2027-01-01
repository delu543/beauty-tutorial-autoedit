"""Local-only, original-file read access. Write discoveries as draft records."""

import platform
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from .color import prepare
from .paths import HOME, ROOT, cmd, dump, external, probe, read, require, sha, within
from .preferences import locked
from .space import check


class StableFilter(np.ndarray):
    """Direct contraction avoids spurious BLAS floating-point flags on Apple Silicon."""

    def __matmul__(self, spectrum):
        mel = np.einsum("ij,jk->ik", np.asarray(self), spectrum, optimize=False)
        require(np.isfinite(mel).all(), "Nonfinite speech features")
        return mel


def inspect(folder, name, transcribe=False, model=None):
    d = external(folder)
    src = within(within(d, "inputs"), name)
    require(src.is_file(), "Input file not found")
    notes = within(d, "notes")
    dest = within(notes, src.stem + ("-speech" if transcribe else "-source"))
    model_path = external(model) if model else HOME / "asr"
    recipe = {"input": sha(src), "filename": src.name, "version": sha(ROOT / "release.json")}
    if transcribe:
        recipe.update(
            model={
                f.name: sha(f)
                for f in model_path.iterdir()
                if f.is_file() and f.suffix in (".json", ".bin", ".txt")
            }
        )
    with locked(notes):
        receipt = dest / "analysis.json"
        if receipt.is_file():
            try:
                state = read(receipt)
                if (
                    state["recipe"] == recipe
                    and state["outputs"]
                    and all(
                        within(dest, key).is_file() and sha(within(dest, key)) == value
                        for key, value in state["outputs"].items()
                    )
                ):
                    print("Reused verified analysis:", dest)
                    return dest
            except (OSError, KeyError, TypeError, ValueError):
                pass
        with TemporaryDirectory(dir=notes, prefix=".pending-") as temp:
            ready = Path(temp) / "ok"
            ready.mkdir()
            _analyze(d, src, ready, transcribe, model_path)
            outputs = {f.name: sha(f) for f in ready.iterdir() if f.is_file()}
            dump(ready / "analysis.json", dict(recipe=recipe, outputs=outputs))
            if dest.exists():
                archive = within(notes, "history")
                archive.mkdir(exist_ok=True)
                dest.rename(
                    archive
                    / (dest.name + "-" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f"))
                )
            ready.rename(dest)
    print("Local review:", dest)
    return dest


@lru_cache(maxsize=1)
def recognizer(model, fingerprint):
    # Share one model across all authorised takes in this analysis process.
    from faster_whisper import WhisperModel

    engine = WhisperModel(
        str(model), device="cpu", compute_type="int8", local_files_only=True, cpu_threads=5
    )
    if platform.system() == "Darwin" and platform.machine() == "arm64":
        extractor = engine.feature_extractor
        extractor.mel_filters = extractor.mel_filters.view(StableFilter)
    return engine


def _analyze(d, src, dest, transcribe, model):
    if not transcribe:
        data = probe(src)
        check(dest, int(float(data["format"].get("duration", 0)) * 225000), "原声和审片图")
        dump(dest / "metadata.json", data)
        if any(t["codec_type"] == "video" for t in data["streams"]):
            view, info = prepare(
                d, src, next(t for t in data["streams"] if t["codec_type"] == "video")
            )
            if info:
                dump(dest / "color.json", info)
            cmd(
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-n",
                "-protocol_whitelist",
                "file,pipe",
                "-i",
                view,
                "-an",
                "-vf",
                "fps=1/2,scale=384:-2,tile=4x5",
                "-q:v",
                "3",
                dest / "source-%04d.jpg",
            )
        if any(t["codec_type"] == "audio" for t in data["streams"]):
            cmd(
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-n",
                "-protocol_whitelist",
                "file,pipe",
                "-i",
                src,
                "-map",
                "0:a:0",
                "-vn",
                "-ar",
                "48000",
                "-ac",
                "2",
                dest / "listen.wav",
            )
    else:
        fingerprint = tuple(
            (p.name, p.stat().st_size, p.stat().st_mtime_ns)
            for p in sorted(model.iterdir())
            if p.is_file()
        )
        engine = recognizer(model, fingerprint)
        from opencc import OpenCC

        simplified = OpenCC("t2s")
        dictionary = read(ROOT / "assets/beauty-words.json")
        segments, _ = engine.transcribe(
            str(src),
            language="zh",
            word_timestamps=True,
            beam_size=5,
            initial_prompt=dictionary["prompt"],
            condition_on_previous_text=False,
        )
        words = []
        for s in segments:
            text = simplified.convert(s.text).strip()
            if not text or s.end <= s.start:
                continue
            words.append(
                dict(
                    start=s.start,
                    stop=s.end,
                    text=text,
                    original=s.text,
                    words=[[w.start, w.end, simplified.convert(w.word)] for w in (s.words or [])],
                    uncertain=[
                        [w.start, w.end, w.word] for w in (s.words or []) if w.probability < 0.55
                    ],
                    no_speech=round(s.no_speech_prob, 4),
                )
            )
        dump(dest / "draft.json", words)
        dump(dest / "listen-again.json", attention(words, dictionary))


def attention(rows, dictionary):
    out = []
    for row in rows:
        terms = [
            dict(heard=x, compare=choices)
            for x, choices in dictionary["hear_again"].items()
            if x in row["text"]
        ]
        if terms or row.get("uncertain") or row.get("no_speech", 0) > 0.48:
            out.append(
                dict(
                    start=max(0, row["start"] - 0.32),
                    stop=row["stop"] + 0.32,
                    terms=terms,
                    uncertain=row.get("uncertain", []),
                    text=row["text"],
                )
            )
    return out
