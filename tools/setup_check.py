#!/usr/bin/env python3
"""First-run check: is this machine ready, and what is the next step?

Checks Python and the dependencies, whether config/config.json is filled in,
whether credentials exist, and which optional pieces (image provider,
yt-dlp, whisper) are present. With --language/--region it also writes those two
values into config/config.json. It changes nothing else, asks nothing and
opens no browser; Google authorisation stays with auth_setup.py.

No credentials yet? `python3 tools/demo.py` runs the whole harness on invented
data first.
"""
import importlib
import json
import shutil
import sys

from lib import base  # noqa: F401
from lib.contract import BASE_DIR, CONFIG_DIR, SOURCE_CONFIG, emit, envelope, main, parser

TOOL = "setup_check"
REQUIRED = {"google.auth": "google-auth", "googleapiclient": "google-api-python-client",
            "yaml": "PyYAML", "PIL": "Pillow"}


def check() -> list[dict]:
    out = []
    ok = sys.version_info >= (3, 10)
    out.append({"item": "Python >= 3.10", "ok": ok, "detail": sys.version.split()[0],
                "fix": None if ok else "install Python 3.10 or newer"})
    for mod, pkg in REQUIRED.items():
        try:
            importlib.import_module(mod)
            out.append({"item": f"package {pkg}", "ok": True, "detail": "installed", "fix": None})
        except ImportError:
            out.append({"item": f"package {pkg}", "ok": False, "detail": "missing",
                        "fix": "pip install -r requirements.txt"})
    cfg_path = CONFIG_DIR / "config.json"
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        cfg = {}
    out.append({"item": "config: language and region",
                "ok": bool(cfg.get("language") and cfg.get("region")),
                "detail": f"{cfg.get('language')}/{cfg.get('region')}",
                "fix": "python3 tools/setup_check.py --language es --region es"})
    out.append({"item": "config: channel_context", "ok": bool(cfg.get("channel_context")),
                "detail": "filled" if cfg.get("channel_context") else "empty",
                "fix": "describe the channel in config/config.json (or run /kickoff)"})
    have_creds = (BASE_DIR / "client_secrets.json").exists() or any(
        f for f in (BASE_DIR / "data" / "auth").glob("*") if f.name != ".gitkeep")
    out.append({"item": "Google credentials", "ok": have_creds,
                "detail": "found" if have_creds else "not found",
                "fix": "follow the install guide, then python3 tools/auth_setup.py "
                       "(or try python3 tools/demo.py meanwhile)"})
    for exe, why in (("yt-dlp", "captions"), ("whisper-cli", "local transcription")):
        out.append({"item": f"optional: {exe}", "ok": shutil.which(exe) is not None,
                    "detail": why, "fix": f"only needed for {why}"})
    return out


def run():
    p = parser(__doc__)
    p.add_argument("--language", help="two-letter code written to config.json")
    p.add_argument("--region", help="two-letter code written to config.json")
    args = p.parse_args()
    if args.language or args.region:
        path = CONFIG_DIR / "config.json"
        cfg = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if args.language:
            cfg["language"] = args.language.lower()[:2]
        if args.region:
            cfg["region"] = args.region.lower()[:2]
        path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    rows = check()
    required_ok = all(r["ok"] for r in rows if not r["item"].startswith("optional"))
    emit(envelope(TOOL, SOURCE_CONFIG, {"ready": required_ok, "checks": rows,
         "next": next((r["fix"] for r in rows if not r["ok"] and r["fix"]
                       and not r["item"].startswith("optional")), None)}, {}, False,
         notes=["Configuration check, not a measurement."]), args,
         lambda e: "\n".join(f"{'OK ' if r['ok'] else 'NO '} {r['item']}: {r['detail']}"
                             + (f"  -> {r['fix']}" if not r["ok"] and r["fix"] else "")
                             for r in e["data"]["checks"]))


if __name__ == "__main__":
    main(TOOL, run)
