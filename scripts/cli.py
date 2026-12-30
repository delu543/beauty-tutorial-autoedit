#!/usr/bin/env python3
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine.paths import ROOT, dump, external


def main():
    parser = argparse.ArgumentParser(prog="beauty")
    actions = parser.add_subparsers(dest="action", required=True)
    for name in (
        "prepare",
        "render",
        "verify",
        "inspect",
        "transcribe",
        "brief",
        "init",
        "intake",
        "smoke",
        "test",
    ):
        sub = actions.add_parser(name)
        if name == "test":
            continue
        sub.add_argument("project")
        if name == "intake":
            sub.add_argument("files", nargs="+")
        if name == "init":
            sub.add_argument("--profile", default="calm-editorial-beauty")
            sub.add_argument("--example", action="store_true")
        if name in ("prepare", "render", "verify"):
            sub.add_argument("run")
        if name in ("inspect", "transcribe"):
            sub.add_argument("input")
        if name == "transcribe":
            sub.add_argument("--model")
        if name == "brief":
            sub.add_argument("--questions")
    a = parser.parse_args()
    if a.action == "intake":
        from engine.baseline import verify
        from engine.intake import ingest

        verify()
        return ingest(a.project, a.files)
    if a.action == "init":
        from scripts.new_project import create

        return create(a.project, a.profile, a.example)
    if a.action == "brief":
        from tools.brief.export import export

        return export(a.project, a.questions)
    if a.action in ("inspect", "transcribe"):
        from engine.ingest import inspect

        return inspect(a.project, a.input, a.action == "transcribe", getattr(a, "model", None))
    if a.action == "test":
        import unittest

        suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        if not result.wasSuccessful():
            raise SystemExit(1)
        return
    if a.action == "smoke":
        from tests.smoke import run

        return run(external(a.project))
    from engine import audio, cards, picture, practice, qc
    from engine.baseline import verify
    from engine.project import Project

    verify()
    p = Project(a.project, a.run if a.action == "verify" else None).compile()
    if a.action == "verify":
        return qc.recheck(p, p.run_path(a.run))
    run = p.create_run(a.run)
    layers = picture.preflight(p, run)
    report = audio.mix(p, run)
    print(
        "PASS",
        len(p.action_report),
        "actions",
        len(p.cues),
        "subtitles",
        len(layers.rects),
        "layers |",
        len(p.data["voice"]) * 2,
        "edges | cut-alerts.json = []",
        report,
        flush=True,
    )
    if a.action == "prepare":
        print("Audition and plate review:", run)
        return
    dump(run / "qc/provenance.json", p.provenance(run))
    picture.encode(p, run, layers)
    cards.create(p, run)
    practice.page(p, run)
    qc.verify(p, run)
    qc.seal(p, run)


if __name__ == "__main__":
    main()
