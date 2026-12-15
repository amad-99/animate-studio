"""SRT/ASS subtitle I/O and dialogue → timed cue conversion."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, TypedDict

class SubtitleCue(TypedDict, total=False):
    startMs: int
    endMs: int
    text: str
    speaker: str


_SRT_TS = re.compile(
    r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})",
)


def _ts_to_ms(h: str, m: str, s: str, ms: str) -> int:
    return int(h) * 3_600_000 + int(m) * 60_000 + int(s) * 1_000 + int(ms.ljust(3, "0")[:3])


def _ms_to_srt(ts_ms: int) -> str:
    ts_ms = max(0, int(ts_ms))
    h, rem = divmod(ts_ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1_000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _ms_to_ass(ts_ms: int) -> str:
    ts_ms = max(0, int(ts_ms))
    h, rem = divmod(ts_ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1_000)
    cs = ms // 10
    return f"{h:d}:{m:02d}:{s:02d}.{cs:02d}"


def _normalize_cue(raw: dict[str, Any]) -> SubtitleCue:
    start = raw.get("startMs", raw.get("start_ms", raw.get("start", 0)))
    end = raw.get("endMs", raw.get("end_ms", raw.get("end", 0)))
    text = str(raw.get("text", raw.get("line", ""))).strip()
    speaker = str(raw.get("speaker", raw.get("name", ""))).strip()
    if isinstance(start, float) and start < 1000 and "Ms" not in raw:
        start_ms = int(start * 1000)
    else:
        start_ms = int(start)
    if isinstance(end, float) and end < 1000 and "Ms" not in raw:
        end_ms = int(end * 1000)
    else:
        end_ms = int(end)
    if end_ms <= start_ms:
        end_ms = start_ms + max(800, len(text) * 40)
    cue: SubtitleCue = {"startMs": start_ms, "endMs": end_ms, "text": text}
    if speaker:
        cue["speaker"] = speaker
    return cue


def write_srt(cues: list[dict[str, Any]], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    blocks: list[str] = []
    for i, raw in enumerate(cues, start=1):
        c = _normalize_cue(raw)
        blocks.append(
            f"{i}\n{_ms_to_srt(c['startMs'])} --> {_ms_to_srt(c['endMs'])}\n{c['text']}\n",
        )
    path.write_text("\n".join(blocks).rstrip() + "\n", encoding="utf-8")
    return path


def write_ass(cues: list[dict[str, Any]], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    header = (
        "[Script Info]\n"
        "Title: Anime Motion Studio\n"
        "ScriptType: v4.00+\n"
        "WrapStyle: 0\n"
        "ScaledBorderAndShadow: yes\n"
        "YCbCr Matrix: TV.709\n"
        "\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,Arial,48,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,"
        "-1,0,0,0,100,100,0,0,1,2,1,2,40,40,40,1\n"
        "\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines = [header]
    for raw in cues:
        c = _normalize_cue(raw)
        name = c.get("speaker", "")
        text = c["text"].replace("\n", r"\N")
        lines.append(
            f"Dialogue: 0,{_ms_to_ass(c['startMs'])},{_ms_to_ass(c['endMs'])},"
            f"Default,{name},0,0,0,,{text}\n",
        )
    path.write_text("".join(lines), encoding="utf-8")
    return path


def read_srt(path: str | Path) -> list[SubtitleCue]:
    path = Path(path)
    raw = path.read_text(encoding="utf-8-sig")
    cues: list[SubtitleCue] = []
    for block in re.split(r"\n\s*\n", raw.strip()):
        block = re.sub(r"^\d+\s*\n", "", block.strip(), count=1)
        if block.strip():
            cues.extend(_parse_srt_block(block + "\n"))
    return cues


def _parse_srt_block(block: str) -> list[SubtitleCue]:
    m = _SRT_TS.search(block)
    if not m:
        return []
    start_ms = _ts_to_ms(*m.groups()[:4])
    end_ms = _ts_to_ms(*m.groups()[4:])
    text_lines = block[m.end() :].strip().splitlines()
    text = "\n".join(text_lines).strip()
    speaker = ""
    if ":" in text.split("\n", 1)[0] and len(text.split(":", 1)[0]) < 32:
        head, _, rest = text.partition(":")
        if rest:
            speaker, text = head.strip(), rest.strip()
    return [{"startMs": start_ms, "endMs": end_ms, "text": text, "speaker": speaker}]


def dialogue_to_cues(project_panels_or_dialogue: Any) -> list[SubtitleCue]:
    """Convert project panels, shot list, or flat dialogue dicts to subtitle cues."""
    if project_panels_or_dialogue is None:
        return []

    if isinstance(project_panels_or_dialogue, dict):
        if "panels" in project_panels_or_dialogue:
            return dialogue_to_cues(project_panels_or_dialogue["panels"])
        if "dialogue" in project_panels_or_dialogue:
            return dialogue_to_cues(project_panels_or_dialogue["dialogue"])
        if "shots" in project_panels_or_dialogue:
            return _cues_from_shots(project_panels_or_dialogue["shots"])

    items = list(project_panels_or_dialogue)
    cues: list[SubtitleCue] = []
    t_ms = 0

    for item in items:
        if isinstance(item, dict) and "dialogue" in item and isinstance(item["dialogue"], list):
            panel_ms = int(float(item.get("duration", 3.0)) * 1000)
            lines = item["dialogue"]
            if not lines:
                t_ms += panel_ms
                continue
            slice_ms = max(500, panel_ms // max(len(lines), 1))
            for j, line in enumerate(lines):
                if isinstance(line, str):
                    line = {"text": line}
                if not isinstance(line, dict):
                    continue
                start = t_ms + j * slice_ms
                end = start + slice_ms
                cues.append(_normalize_cue({**line, "startMs": start, "endMs": end}))
            t_ms += panel_ms
        elif isinstance(item, dict):
            if "startMs" in item or "text" in item or "line" in item:
                c = _normalize_cue(item)
                if "startMs" not in item and "start_ms" not in item:
                    c["startMs"] = t_ms
                    c["endMs"] = t_ms + max(800, len(c["text"]) * 45)
                    t_ms = c["endMs"]
                cues.append(c)
            elif "duration" in item and "panels" not in item:
                t_ms += int(float(item["duration"]) * 1000)
        elif isinstance(item, str):
            end = t_ms + max(800, len(item) * 45)
            cues.append({"startMs": t_ms, "endMs": end, "text": item, "speaker": ""})
            t_ms = end

    return cues


def _cues_from_shots(shots: list[Any]) -> list[SubtitleCue]:
    cues: list[SubtitleCue] = []
    t_ms = 0
    for shot in shots:
        dur = int(float(shot.get("duration", 2.0)) * 1000) if isinstance(shot, dict) else 2000
        dlg = shot.get("dialogue", []) if isinstance(shot, dict) else []
        if dlg:
            slice_ms = max(500, dur // max(len(dlg), 1))
            for j, line in enumerate(dlg):
                if isinstance(line, str):
                    line = {"text": line}
                start = t_ms + j * slice_ms
                cues.append(_normalize_cue({**line, "startMs": start, "endMs": start + slice_ms}))
        t_ms += dur
    return cues