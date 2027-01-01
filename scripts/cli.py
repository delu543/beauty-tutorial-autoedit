#!/usr/bin/env python3
import argparse
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine.paths import ROOT, dump, external


def main():
    parser = argparse.ArgumentParser(prog="beauty")
    actions = parser.add_subparsers(dest="action", required=True)
    from engine import preferences

    for name in ("tune", "preferences"):
        sub = actions.add_parser(name)
        if name == "tune":
            sub.add_argument("project")
            sub.add_argument("--target")
        else:
            sub.add_argument("--scope", default="all")
            sub.add_argument("--confirmed", action="store_true")
        opt = sub.add_mutually_exclusive_group(required=name == "tune")
        opt.add_argument("--set", type=json.loads)
        opt.add_argument("--undo", action="store_true")
    sub = actions.add_parser("music")
    modes = sub.add_subparsers(dest="mode", required=True)
    modes.add_parser("folder")
    add = modes.add_parser("register")
    add.add_argument("identifier")
    add.add_argument("filename")
    add.add_argument("--license", required=True)
    add.add_argument("--platform", action="append", required=True)
    add.add_argument("--mood", required=True)
    add.add_argument("--until")
    add.add_argument("--confirmed", action="store_true")
    revoke = modes.add_parser("revoke")
    revoke.add_argument("identifier")
    revoke.add_argument("--confirmed", action="store_true")
    for name in ("list", "use"):
        sub = modes.add_parser(name)
        sub.add_argument("--platform", required=True)
        sub.add_argument("--mood")
        if name == "use":
            sub.add_argument("project")
            sub.add_argument("--id")
            sub.add_argument("--offset", type=float, default=0)
    sub = actions.add_parser("conform")
    sub.add_argument("project")
    sub.add_argument("--apply", action="store_true")
    sub = actions.add_parser("direct")
    sub.add_argument("project")
    sub.add_argument("--kind", choices=("auto", "tutorial", "talk", "course"), default="auto")
    for opt in ("camera", "voice", "model", "title"):
        sub.add_argument("--" + opt)
    sub.add_argument("--apply", action="store_true")
    sub = actions.add_parser("preview-clip")
    for key in ("project", "start", "end"):
        sub.add_argument(key)
    for name in (
        "prepare",
        "render",
        "verify",
        "deliver",
        "inspect",
        "transcribe",
        "brief",
        "init",
        "intake",
        "smoke",
        "smoke-mobile",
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
        if name in ("prepare", "render", "verify", "deliver"):
            sub.add_argument("run")
        if name in ("inspect", "transcribe"):
            sub.add_argument("input")
        if name == "transcribe":
            sub.add_argument("--model")
        if name == "brief":
            sub.add_argument("--questions")
    a = parser.parse_args()
    if a.action in ("preferences", "tune", "music"):
        from engine.baseline import verify

        verify()
        if a.action == "preferences":
            data = (
                preferences.load()
                if a.set is None and not a.undo
                else preferences.update(a.scope, a.set, a.confirmed, a.undo)
            )
            print(json.dumps(data, ensure_ascii=False))
            return
        if a.action == "tune":
            return preferences.tune(a.project, a.set, a.target, a.undo)
        from engine import music

        if a.mode == "folder":
            print(music.files()[1])
        elif a.mode == "register":
            print(
                music.register(
                    a.identifier, a.filename, a.license, a.platform, a.mood, a.until, a.confirmed
                )
            )
        elif a.mode == "list":
            print(
                json.dumps(
                    [
                        dict(id=k, mood=item["mood"], seconds=item["seconds"])
                        for k, _, item in music.select(a.platform, a.mood)
                    ],
                    ensure_ascii=False,
                )
            )
        elif a.mode == "revoke":
            music.revoke(a.identifier, a.confirmed)
        else:
            music.use(a.project, a.platform, a.id, a.mood, a.offset)
        return
    if a.action == "conform":
        from engine.baseline import verify
        from engine.selects import conform

        verify()
        return conform(a.project, a.apply)
    if a.action == "direct":
        from engine.baseline import verify
        from engine.director import analyze

        verify()
        return analyze(a.project, a.kind, a.camera, a.voice, a.title, a.apply, a.model)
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
    if a.action == "smoke-mobile":
        from tests.mobile import run

        return run(external(a.project))
    if a.action == "smoke":
        from tests.smoke import run

        return run(external(a.project))
    from engine import audio, cards, picture, practice, qc
    from engine.baseline import verify
    from engine.project import Project

    verify()
    p = Project(
        a.project,
        a.run if a.action in ("verify", "deliver") else None,
        preview=a.action == "preview-clip",
    ).compile()
    if a.action in ("verify", "deliver"):
        return qc.recheck(p, p.run_path(a.run), a.action == "deliver")
    from engine.preview import preview, remember

    if a.action == "preview-clip":
        return preview(p, a.start, a.end)
    from engine.space import render_space

    render_space(p)
    run = p.create_run(a.run)
    layers = picture.preflight(p, run)
    report = audio.mix(p, run)
    remember(p, run)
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
    if p.cards:
        cards.create(p, run)
    if p.practice:
        practice.page(p, run)
    qc.verify(p, run)
    qc.seal(p, run)


if __name__ == "__main__":
    if sys.argv[1:2] in (["test"], ["smoke"], ["smoke-mobile"]):
        with TemporaryDirectory() as tmp:
            os.environ["BEAUTY_CREATOR_HOME"] = str(Path(tmp).resolve() / ".creator")
            main()
    else:
        main()
