"""Optional Remotion Lambda / Cloud Run remote render hook."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from scripts.config import get_config
from scripts.renderer import log


def _local_hint() -> str:
    return (
        "No cloud render endpoint configured. Set REMOTION_LAMBDA_FUNCTION or "
        "CLOUD_RUN_RENDER_URL, or render locally via scripts.remotion_bridge "
        "(run_remotion_render / render_via_remotion)."
    )


def render_remote(manifest_path: str | Path, out_url_or_path: str | Path) -> dict[str, Any]:
    """Submit a render manifest to Remotion Lambda or Cloud Run; return result metadata."""
    manifest_path = Path(manifest_path)
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Manifest not found: {manifest_path}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    out_target = str(out_url_or_path)
    cfg = get_config()
    timeout = cfg.anime_api_timeout

    lam_fn = os.environ.get("REMOTION_LAMBDA_FUNCTION")
    cloud_run = os.environ.get("CLOUD_RUN_RENDER_URL")

    if not lam_fn and not cloud_run:
        raise RuntimeError(_local_hint())

    payload = {
        "manifest": manifest,
        "manifestPath": str(manifest_path.resolve()),
        "output": out_target,
    }

    if lam_fn:
        url = os.environ.get("REMOTION_LAMBDA_INVOKE_URL", "").strip()
        if not url:
            region = os.environ.get("REMOTION_LAMBDA_REGION", "us-east-1")
            url = f"https://lambda.{region}.amazonaws.com/2015-03-31/functions/{lam_fn}/invocations"
        payload["functionName"] = lam_fn
        auth = os.environ.get("REMOTION_LAMBDA_AUTH")
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "anime-motion-studio/2.0",
        }
        if auth:
            headers["Authorization"] = auth
        log(f"[cloud_render] invoking Lambda → {lam_fn}")
    else:
        url = cloud_run  # type: ignore[assignment]
        key = os.environ.get("CLOUD_RUN_RENDER_API_KEY")
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "anime-motion-studio/2.0",
        }
        if key:
            headers["Authorization"] = f"Bearer {key}"
        log(f"[cloud_render] POST Cloud Run → {url}")

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        method="POST",
        headers=headers,
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            ctype = r.headers.get("Content-Type", "")
    except urllib.error.URLError as e:
        raise RuntimeError(f"Cloud render request failed: {e}") from e

    if ctype.startswith("application/json") or body[:1] in (b"{", b"["):
        result: dict[str, Any] = json.loads(body.decode())
    else:
        result = {"output": out_target, "raw": body.decode(errors="replace")[:500]}

    result.setdefault("engine", "cloud")
    result.setdefault("manifest", str(manifest_path.resolve()))
    return result