"""Local-only, original-file read access. Write discoveries as draft records."""

import platform

import numpy as np

from .color import prepare
from .paths import HOME, cmd, dump, external, probe, require, within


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
    dest = within(d, "notes") / (src.stem + ("-speech" if transcribe else "-source"))
    dest.mkdir(exist_ok=False, mode=0o700)
    if not transcribe:
        data = probe(src)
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
        from faster_whisper import WhisperModel

        engine = WhisperModel(
            str(external(model) if model else HOME / "asr"),
            device="cpu",
            compute_type="int8",
            local_files_only=True,
            cpu_threads=3,
        )
        if platform.system() == "Darwin" and platform.machine() == "arm64":
            extractor = engine.feature_extractor
            extractor.mel_filters = extractor.mel_filters.view(StableFilter)
        segments, _ = engine.transcribe(str(src), language="zh", word_timestamps=True, beam_size=5)
        words = [
            {
                "start": s.start,
                "stop": s.end,
                "text": s.text,
                "words": [[w.start, w.end, w.word] for w in (s.words or [])],
            }
            for s in segments
        ]
        dump(dest / "draft.json", words)
    print("Local review:", dest)
