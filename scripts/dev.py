"""Developer task runner: install, test, typecheck, preview, render, doctor."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

STUDIO = ROOT / "studio"


def _run(cmd: list[str], *, cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    from scripts.renderer import log
    log(f"[dev] {' '.join(cmd)}")
    return subprocess.run(
        cmd,
        cwd=str(cwd or ROOT),
        check=check,
        shell=(sys.platform == "win32"),
    )


def cmd_install(_args: argparse.Namespace) -> int:
    reqs = ROOT / "requirements.txt"
    if reqs.is_file():
        _run([sys.executable, "-m", "pip", "install", "-r", str(reqs)])
    else:
        _run([sys.executable, "-m", "pip", "install", "-e", "."])
    if (STUDIO / "package.json").is_file():
        _run(["npm", "install"], cwd=STUDIO)
    return 0


def cmd_test(_args: argparse.Namespace) -> int:
    return _run([sys.executable, "-m", "pytest", "-q"], check=False).returncode


def cmd_typecheck(_args: argparse.Namespace) -> int:
    if not (STUDIO / "package.json").is_file():
        print("studio/package.json missing", file=sys.stderr)
        return 1
    return _run(["npm", "run", "typecheck"], cwd=STUDIO, check=False).returncode


def cmd_preview(_args: argparse.Namespace) -> int:
    if not (STUDIO / "package.json").is_file():
        print("studio/package.json missing", file=sys.stderr)
        return 1
    _run(["npx", "remotion", "studio"], cwd=STUDIO, check=False)
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    from scripts.remotion_bridge import run_remotion_render, remotion_ready

    if not remotion_ready():
        print("Remotion studio not ready (node + studio/package.json)", file=sys.stderr)
        return 1
    out = Path(args.output or ROOT / "outputs" / "dev_render.mp4")
    result = run_remotion_render(
        out,
        composition=args.composition,
        frames=args.frames,
        codec=args.codec,
        crf=args.crf,
        preview_studio=args.preview_studio,
    )
    print(json.dumps(result, indent=2))
    return 0


def cmd_doctor(_args: argparse.Namespace) -> int:
    from scripts.remotion_bridge import doctor
    from scripts.renderer import find_ffmpeg

    info = doctor()
    info["ffmpeg"] = find_ffmpeg()
    print(json.dumps(info, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Anime Motion Studio dev tasks")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("install", help="pip install + npm install in studio")
    sub.add_parser("test", help="run pytest")
    sub.add_parser("typecheck", help="npm run typecheck in studio")
    sub.add_parser("preview", help="npx remotion studio")
    sub.add_parser("doctor", help="remotion_bridge.doctor + ffmpeg path")

    p_render = sub.add_parser("render", help="delegate to remotion_bridge.run_remotion_render")
    p_render.add_argument("-o", "--output", default=None)
    p_render.add_argument("--composition", default="AnimeEpisode")
    p_render.add_argument("--frames", default=None)
    p_render.add_argument("--codec", default="h264")
    p_render.add_argument("--crf", type=int, default=18)
    p_render.add_argument("--preview-studio", action="store_true")

    args = parser.parse_args(argv)
    handlers = {
        "install": cmd_install,
        "test": cmd_test,
        "typecheck": cmd_typecheck,
        "preview": cmd_preview,
        "render": cmd_render,
        "doctor": cmd_doctor,
    }
    return handlers[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())