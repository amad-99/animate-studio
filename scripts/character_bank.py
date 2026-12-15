"""Character sheet bank for outfit / hair / scar consistency across cuts."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from scripts.schemas import CharacterSheet


def _cv2():
    try:
        import cv2
        return cv2
    except ImportError:
        return None


class CharacterBank:
    def __init__(self, project_dir):
        self.root = Path(project_dir) / "characters"
        self.root.mkdir(parents=True, exist_ok=True)
        self.manifest_path = self.root / "manifest.json"
        self.characters: list[CharacterSheet] = []
        if self.manifest_path.is_file():
            self._load()

    def _load(self):
        data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        self.characters = [CharacterSheet.model_validate(c) if hasattr(CharacterSheet, "model_validate")
                           else CharacterSheet(**c) for c in data.get("characters", [])]

    def save(self):
        payload = {
            "characters": [c.model_dump() if hasattr(c, "model_dump") else c.__dict__
                           for c in self.characters]
        }
        self.manifest_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    def add_ref(self, path, char_id: str | None = None, name: str = "") -> CharacterSheet:
        path = Path(path)
        cid = char_id or f"char{len(self.characters) + 1}"
        dest_dir = self.root / cid
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / path.name
        if path.resolve() != dest.resolve():
            shutil.copy2(path, dest)
        existing = next((c for c in self.characters if c.id == cid), None)
        if existing:
            if str(dest) not in existing.ref_images:
                existing.ref_images.append(str(dest.resolve()))
            if name:
                existing.name = name
            self.save()
            return existing
        sheet = CharacterSheet(id=cid, name=name or cid, ref_images=[str(dest.resolve())])
        self.characters.append(sheet)
        self.save()
        return sheet

    def add_refs(self, paths) -> list[CharacterSheet]:
        return [self.add_ref(p, char_id=f"char{i + 1}") for i, p in enumerate(paths)]

    def auto_crop_fighters(self, panel: Image.Image, max_chars: int = 2) -> list[Image.Image]:
        """Heuristic: largest bright/content blobs that look like standing figures."""
        cv2 = _cv2()
        w, h = panel.size
        gray = np.asarray(panel.convert("L"))
        crops = []
        if cv2 is None:
            # Center thirds as weak fallback
            for i in range(min(max_chars, 2)):
                x0 = int(w * (0.1 + 0.35 * i))
                x1 = int(x0 + w * 0.4)
                crops.append(panel.crop((x0, int(h * 0.05), min(x1, w), int(h * 0.95))))
            return crops
        edges = cv2.Canny(gray, 50, 150)
        edges = cv2.dilate(edges, np.ones((5, 5), np.uint8), iterations=2)
        n, labels, stats, _ = cv2.connectedComponentsWithStats(edges, connectivity=8)
        scored = []
        for i in range(1, n):
            x, y, bw, bh, area = stats[i]
            if area < 0.02 * w * h or bh < h * 0.25:
                continue
            aspect = bh / max(bw, 1)
            if aspect < 1.1:  # prefer taller-than-wide (standing figure)
                continue
            scored.append((area * aspect, x, y, bw, bh))
        scored.sort(reverse=True)
        for _, x, y, bw, bh in scored[:max_chars]:
            pad = int(0.04 * max(w, h))
            x0, y0 = max(0, x - pad), max(0, y - pad)
            x1, y1 = min(w, x + bw + pad), min(h, y + bh + pad)
            crops.append(panel.crop((x0, y0, x1, y1)))
        return crops

    def harvest_from_panel(self, panel: Image.Image, panel_id: str = "panel") -> list[CharacterSheet]:
        crops = self.auto_crop_fighters(panel)
        sheets = []
        for i, crop in enumerate(crops):
            cid = f"{panel_id}_fighter{i + 1}"
            dest = self.root / cid / "auto.png"
            dest.parent.mkdir(parents=True, exist_ok=True)
            crop.save(dest)
            sheets.append(self.add_ref(dest, char_id=cid, name=cid))
        return sheets

    def all_ref_paths(self) -> list[str]:
        paths = []
        for c in self.characters:
            paths.extend(c.ref_images)
        return paths
