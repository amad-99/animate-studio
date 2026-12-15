"""Cross-language bridge: StoryboardProject → RenderManifest → Zod-compatible JSON."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def test_render_manifest_schema_file_exists():
    schema = ROOT / "schemas" / "render_manifest.schema.json"
    assert schema.is_file()
    data = json.loads(schema.read_text(encoding="utf-8"))
    assert data.get("title") == "RenderManifest"
    assert "manifestVersion" in data["properties"]


def test_storyboard_to_manifest_roundtrip(tmp_path):
    from scripts.render_manifest import RenderManifest
    from scripts.remotion_bridge import storyboard_to_manifest, write_manifest
    from scripts.schemas import ShotSpec, StoryboardProject

    project = StoryboardProject(
        project_id="bridge_test",
        style="studio-ghibli",
        aspect="16:9",
        fps=24,
        model="offline",
        shots=[
            ShotSpec(id="s1", role="establish", duration=2.0, start_frame=""),
            ShotSpec(id="s2", role="hold", duration=2.0, transition="crossfade", transition_duration=0.3),
        ],
    )
    manif = storyboard_to_manifest(project)
    assert isinstance(manif, RenderManifest)
    assert manif.manifestVersion == "3.0"
    assert manif.projectId == "bridge_test"
    assert len(manif.shots) == 2
    assert manif.fps == 24
    errs = manif.validate_contract()
    assert errs == []

    out = tmp_path / "project_manifest.json"
    write_manifest(manif, out)
    loaded = RenderManifest.from_json(out)
    assert loaded.projectId == manif.projectId
    assert loaded.shots[0].id == "s1"


def test_resolve_engine_python_never_requires_node():
    from scripts.remotion_bridge import resolve_engine
    assert resolve_engine("python") == "python"


def test_studio_package_and_zod_mirror():
    pkg = ROOT / "studio" / "package.json"
    assert pkg.is_file()
    zod = ROOT / "studio" / "src" / "schema" / "renderManifest.ts"
    assert zod.is_file()
    text = zod.read_text(encoding="utf-8")
    assert "manifestVersion" in text
    assert "3.0" in text


def test_demo_manifest_valid():
    from scripts.render_manifest import RenderManifest
    demo = ROOT / "studio" / "public" / "project_manifest.json"
    m = RenderManifest.from_json(demo)
    assert m.manifestVersion == "3.0"
    assert m.durationFrames > 0
