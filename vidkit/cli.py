"""vidkit CLI: `vid <subcommand>`."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
from .util import HOME, MODELS, THEMES, VidError, ensure_dir

MODEL_REGISTRY = {
    "whisper-small": ("https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.en.bin",
                      MODELS / "ggml-small.en.bin"),
    "whisper-large": ("https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo.bin",
                      MODELS / "ggml-large-v3-turbo.bin"),
    "kokoro": ("https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx",
               MODELS / "kokoro" / "kokoro-v1.0.onnx"),
    "voices": ("https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin",
               MODELS / "kokoro" / "voices-v1.0.bin"),
}


def _out(obj):
    print(json.dumps(obj, indent=2))


def cmd_doctor(a):
    from .doctor import doctor
    rep = doctor()
    _out(rep)
    return 0 if rep["ok"] else 1


def cmd_probe(a):
    from .probe import probe
    _out(probe(a.file))


def cmd_contact(a):
    from .contact import contact_sheet
    crop = tuple(float(x) for x in a.crop.split(",")) if a.crop else None
    out = a.out or str(Path(a.file).with_suffix("")) + "_contact.png"
    _out(contact_sheet(a.file, out, start=a.start, end=a.end, every=a.every,
                       cols=a.cols, crop=crop, theme=a.theme))


def cmd_phone_sheet(a):
    from .contact import phone_sheet
    at = [float(x) for x in a.at.split(",")] if a.at else None
    out = a.out or str(Path(a.file).with_suffix("")) + "_phone.png"
    _out(phone_sheet(a.file, out, at=at, n=a.n, width=a.width, cols=a.cols))


def cmd_transcribe(a):
    from .transcribe import transcribe
    _out(transcribe(a.file, model=a.model, out_json=a.out))


def cmd_find_event(a):
    from .events import detect_transitions
    region = tuple(float(x) for x in a.region.split(","))
    _out({"transitions": detect_transitions(a.file, region, start=a.start, end=a.end, fps=a.fps)})


def cmd_ocr_find(a):
    from .events import ocr_find
    region = tuple(float(x) for x in a.region.split(",")) if a.region else (0, 0, 1, 1)
    _out({"text": a.text, "ranges": ocr_find(a.file, a.text, region=region, start=a.start, end=a.end)})


def cmd_render(a):
    from .spec import load_spec
    from .render import render
    spec = load_spec(a.spec)
    if a.quality:
        spec["project"]["output"]["quality"] = a.quality
    final = render(spec)
    print(f"\nFINAL: {final}")


def cmd_verify(a):
    from .verify import verify
    wh = tuple(int(x) for x in a.wh.split("x")) if a.wh else None
    rep = verify(a.file, expect_dur=a.expect_dur, expect_wh=wh, expect_fps=a.fps)
    _out(rep)
    return 0 if rep["ok"] else 2


def cmd_preview(a):
    """Phone preview: scaled to --height, bitrate sized to stay under --max-mb."""
    import subprocess
    from .util import media_duration
    src = Path(a.file)
    out = Path(a.out) if a.out else src.with_name(f"{src.stem}-preview-{a.height}p.mp4")
    dur = media_duration(src)
    audio_k = 96
    video_k = max(200, int(a.max_mb * 8 * 1024 * 0.92 / dur) - audio_k)
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
                        "-vf", f"scale=-2:{a.height}", "-c:v", "libx264", "-preset", "medium",
                        "-b:v", f"{video_k}k", "-maxrate", f"{int(video_k*1.5)}k",
                        "-bufsize", f"{video_k*2}k", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", f"{audio_k}k", "-movflags", "+faststart", str(out)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise VidError(f"preview failed: {r.stderr[-1500:]}")
    mb = out.stat().st_size / 1048576
    _out({"preview": str(out), "duration": round(dur, 2), "size_mb": round(mb, 2),
          "video_kbps": video_k, "under_limit": mb < a.max_mb})
    return 0 if mb < a.max_mb else 2


def cmd_themes(a):
    _out({"themes": [p.stem for p in THEMES.glob("*.yaml")]})


def cmd_presets(a):
    import yaml
    from .util import PRESET_DIR
    _out({p.stem: yaml.safe_load(p.read_text()).get("description", "")
          for p in sorted(PRESET_DIR.glob("*.yaml"))})


def cmd_install(a):
    import urllib.request
    for name in a.components:
        if name not in MODEL_REGISTRY:
            print(f"unknown component: {name} (have: {', '.join(MODEL_REGISTRY)})"); continue
        url, dest = MODEL_REGISTRY[name]
        ensure_dir(dest.parent)
        if dest.exists() and not a.force:
            print(f"[skip] {name} already present: {dest}"); continue
        print(f"[fetch] {name} -> {dest}")
        urllib.request.urlretrieve(url, dest)
        print(f"[ok] {dest} ({dest.stat().st_size//1_000_000} MB)")


def cmd_validate(a):
    from .spec import load_spec
    load_spec(a.spec)
    print("spec OK")


def cmd_lint(a):
    from .spec import load_spec
    from .theme import Theme
    from .lint import lint
    spec = load_spec(a.spec)
    rep = lint(spec, Theme.load(spec["project"]["theme"]))
    _out(rep)
    return 0 if rep["ok"] else 1


def build_parser():
    p = argparse.ArgumentParser(prog="vid", description="video-producer toolkit")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("doctor").set_defaults(func=cmd_doctor)
    sub.add_parser("presets").set_defaults(func=cmd_presets)
    sp = sub.add_parser("lint"); sp.add_argument("spec"); sp.set_defaults(func=cmd_lint)
    sub.add_parser("themes").set_defaults(func=cmd_themes)

    sp = sub.add_parser("probe"); sp.add_argument("file"); sp.set_defaults(func=cmd_probe)

    sp = sub.add_parser("contact")
    sp.add_argument("file"); sp.add_argument("--start", type=float, default=0.0)
    sp.add_argument("--end", type=float, default=None); sp.add_argument("--every", type=float, default=3.0)
    sp.add_argument("--cols", type=int, default=5); sp.add_argument("--crop", default=None)
    sp.add_argument("--theme", default="midnight"); sp.add_argument("--out", default=None)
    sp.set_defaults(func=cmd_contact)

    sp = sub.add_parser("phone-sheet", help="frames at phone width (390 px) for legibility QA")
    sp.add_argument("file"); sp.add_argument("--at", default=None, help="t1,t2,... seconds")
    sp.add_argument("--n", type=int, default=6); sp.add_argument("--width", type=int, default=390)
    sp.add_argument("--cols", type=int, default=3); sp.add_argument("--out", default=None)
    sp.set_defaults(func=cmd_phone_sheet)

    sp = sub.add_parser("transcribe"); sp.add_argument("file")
    sp.add_argument("--model", default=None); sp.add_argument("--out", default=None)
    sp.set_defaults(func=cmd_transcribe)

    sp = sub.add_parser("find-event"); sp.add_argument("file")
    sp.add_argument("--region", required=True, help="x,y,w,h fractions")
    sp.add_argument("--start", type=float, default=0.0); sp.add_argument("--end", type=float, default=None)
    sp.add_argument("--fps", type=float, default=5.0); sp.set_defaults(func=cmd_find_event)

    sp = sub.add_parser("ocr-find"); sp.add_argument("file"); sp.add_argument("--text", required=True)
    sp.add_argument("--region", default=None); sp.add_argument("--start", type=float, default=0.0)
    sp.add_argument("--end", type=float, default=None); sp.set_defaults(func=cmd_ocr_find)

    sp = sub.add_parser("render"); sp.add_argument("spec")
    sp.add_argument("--quality", choices=["draft", "final"], default=None); sp.set_defaults(func=cmd_render)

    sp = sub.add_parser("validate"); sp.add_argument("spec"); sp.set_defaults(func=cmd_validate)

    sp = sub.add_parser("verify"); sp.add_argument("file")
    sp.add_argument("--expect-dur", type=float, default=None); sp.add_argument("--wh", default=None)
    sp.add_argument("--fps", type=float, default=None); sp.set_defaults(func=cmd_verify)

    sp = sub.add_parser("preview"); sp.add_argument("file")
    sp.add_argument("--height", type=int, default=540); sp.add_argument("--max-mb", type=float, default=20)
    sp.add_argument("--out", default=None); sp.set_defaults(func=cmd_preview)

    sp = sub.add_parser("install"); sp.add_argument("components", nargs="+")
    sp.add_argument("--force", action="store_true"); sp.set_defaults(func=cmd_install)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args) or 0
    except VidError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
