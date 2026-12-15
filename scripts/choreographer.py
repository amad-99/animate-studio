"""Sakuga fight choreographer: expand one panel/beat into Anticipation→Impact→Aftermath."""
from __future__ import annotations

from scripts.schemas import AudioCue, ImpactEvent, MangaPanel, ShotSpec, StoryboardProject

# Role sequence for action panels
ACTION_BEATS = ("anticipation", "dash", "impact", "follow_through", "aftermath")
DYNAMIC_BEATS = ("anticipation", "impact", "aftermath")
CALM_BEATS = ("hold",)

MOTION_BANK = {
    "anticipation": (
        "character coils for a strike, weight shifts back, dramatic anticipation pose, "
        "low angle, cel-shaded 2D anime sakuga, held breath, dust at feet"
    ),
    "dash": (
        "explosive forward dash, heavy smear frames, motion lines, dynamic 360-degree "
        "camera orbit start, speed rush, cel-shaded 2D anime sakuga"
    ),
    "windup": (
        "arm or blade winds up overhead, stretch frames, intense eyes, "
        "chromatic rim light, cel-shaded 2D anime sakuga"
    ),
    "impact": (
        "devastating impact clash, hit-stop, shattering stone debris, shockwave ring, "
        "stark impact silhouette, dramatic lighting, cel-shaded 2D anime sakuga"
    ),
    "clash": (
        "weapons clash mid-frame, sparks burst, opposing forces freeze for a beat, "
        "high contrast shadows, cel-shaded 2D anime sakuga"
    ),
    "follow_through": (
        "follow-through of the strike, opponent recoils, debris still airborne, "
        "camera whip, smear tails, cel-shaded 2D anime sakuga"
    ),
    "aftermath": (
        "aftermath settle, dust billows, characters breathing hard, slow push-in, "
        "dramatic lighting, cel-shaded 2D anime sakuga"
    ),
    "hold": (
        "cinematic hold on the key pose, subtle breathing, line boil, "
        "dramatic lighting, cel-shaded 2D anime sakuga"
    ),
    "dialogue": (
        "dialogue close-up, subtle facial acting, soft camera drift, "
        "cel-shaded 2D anime sakuga, emotional lighting"
    ),
    "establish": (
        "establishing wide shot, slow crane or push, atmospheric depth, "
        "cel-shaded 2D anime sakuga"
    ),
}

# Anime cinematography grammar
FRAMING = {
    "ECU": "extreme close-up on the eyes, catchlights, emotional intensity",
    "MCU": "medium close-up, shoulders up, clear facial acting",
    "WS": "wide shot, full body in environment, establishing scale",
    "OTS": "over-the-shoulder standoff, opponent soft in foreground",
    "Low-Angle": "low-angle hero shot, powerful silhouette against sky",
}

CAMERA_BANK = {
    "anticipation": f"MCU, {FRAMING['MCU']}, slow push-in",
    "dash": f"WS, {FRAMING['WS']}, tracking side view",
    "windup": f"Low-Angle, {FRAMING['Low-Angle']}",
    "impact": f"MCU, locked frame, restrained impact",
    "clash": f"OTS, {FRAMING['OTS']}",
    "follow_through": "whip pan following the force, WS",
    "aftermath": "slow dolly out, WS to MCU",
    "hold": f"MCU, {FRAMING['MCU']}, subtle ken burns drift",
    "dialogue": f"MCU, {FRAMING['MCU']}",
    "establish": f"WS, {FRAMING['WS']}, slow push",
}

PACING = {
    "ghibli-breath": {"hold_mult": 1.35, "cut_density": 0.6},
    "shonen-escalation": {"hold_mult": 0.85, "cut_density": 1.4},
    "dramatic-reveal": {"hold_mult": 1.15, "cut_density": 0.9},
}

IMPACT_KIND = {
    "impact": "heavy_punch",
    "clash": "sword_clash",
    "dash": "anime_whoosh",
}


def compile_motion_prompt(role: str, mood: str = "action", intensity: str = "shonen",
                          extra: str = "") -> str:
    base = MOTION_BANK.get(role, MOTION_BANK["hold"])
    bits = [base]
    if intensity == "seinen":
        bits.append("gritty debris, ink splatter accents, heavy weight")
    elif intensity == "mild":
        bits.append("clean motion, restrained effects")
    else:
        bits.append("shonen energy, bold silhouettes, aggressive timing")
    if mood == "action":
        bits.append("high-speed fight choreography")
    if extra:
        bits.append(extra)
    return ", ".join(bits)


def predict_impacts(role: str, duration: float, intensity: str = "shonen") -> list[ImpactEvent]:
    """Millisecond-accurate ImpactEvent markers for a shot role."""
    events = []
    if role in ("impact", "clash"):
        t = round(min(max(duration * 0.42, 0.35), duration - 0.25), 3)
        hs = 5 if intensity == "seinen" else (4 if intensity == "shonen" else 2)
        events.append(ImpactEvent(
            t=t, kind=IMPACT_KIND.get(role, "heavy_punch"), intensity=1.0 if intensity != "mild" else 0.6,
            hit_stop_frames=hs, shake=1.2 if intensity != "mild" else 0.5,
            invert=True, chromatic=intensity != "mild"))
    elif role == "dash":
        t = round(duration * 0.25, 3)
        events.append(ImpactEvent(t=t, kind="anime_whoosh", intensity=0.7, hit_stop_frames=0,
                                  shake=0.4, invert=False, chromatic=False))
    elif role == "follow_through":
        t = round(duration * 0.2, 3)
        events.append(ImpactEvent(t=t, kind="ground_shatter", intensity=0.8, hit_stop_frames=2,
                                  shake=0.7, invert=False, chromatic=True))
    return events


def _durations(total: float, roles: tuple[str, ...]) -> list[float]:
    weights = {
        "anticipation": 0.9, "dash": 0.7, "windup": 0.8, "impact": 1.1,
        "clash": 1.0, "follow_through": 0.9, "aftermath": 1.2, "hold": 1.0,
        "dialogue": 1.0, "establish": 1.0,
    }
    w = [weights.get(r, 1.0) for r in roles]
    s = sum(w)
    durs = [max(0.6, total * wi / s) for wi in w]
    # Fix rounding drift
    drift = total - sum(durs)
    durs[-1] = max(0.6, durs[-1] + drift)
    return [round(d, 2) for d in durs]


def expand_panel(panel: MangaPanel | dict, intensity: str = "shonen",
                 beats: int | None = None) -> list[ShotSpec]:
    """Turn one panel into a 3–5 shot action sequence (or a single hold)."""
    if isinstance(panel, dict):
        panel = MangaPanel.model_validate(panel) if hasattr(MangaPanel, "model_validate") else MangaPanel(**panel)
    mood = panel.mood or "calm"
    if mood == "action":
        roles = ACTION_BEATS if (beats or 5) >= 5 else DYNAMIC_BEATS
    elif mood == "dynamic":
        roles = DYNAMIC_BEATS
    else:
        roles = CALM_BEATS
    if beats:
        roles = roles[: max(1, min(beats, len(roles)))]
        if mood == "action" and beats >= 5:
            roles = ACTION_BEATS

    total = float(panel.duration or 3.0)
    # Action sequences need more time
    if len(roles) > 1:
        total = max(total, 1.1 * len(roles))
    durs = _durations(total, roles)
    shots = []
    for i, (role, dur) in enumerate(zip(roles, durs)):
        impacts = predict_impacts(role, dur, intensity)
        sfx = []
        for ev in impacts:
            # whoosh before heavy hits
            if ev.kind in ("heavy_punch", "sword_clash", "explosion"):
                sfx.append(AudioCue(type="whoosh", at=max(0.0, round(ev.t - 0.15, 3)), gain=0.55))
            sfx.append(AudioCue(type=_sfx_alias(ev.kind), at=ev.t, gain=1.0))
            if ev.kind in ("heavy_punch", "sword_clash"):
                sfx.append(AudioCue(type="rumble", at=round(ev.t + 0.2, 3), gain=0.4))
        shots.append(ShotSpec(
            id=f"{panel.id}_{role}",
            role=role,  # type: ignore[arg-type]
            panel_id=panel.id,
            duration=dur,
            start_frame=panel.colorized_image or panel.cleaned_image or panel.image,
            end_frame=panel.colorized_image or panel.cleaned_image or panel.image,
            motion_prompt=compile_motion_prompt(role, mood, intensity),
            camera_prompt=CAMERA_BANK.get(role, ""),
            model="auto",
            impacts=impacts,
            sfx=sfx,
            transition="cut" if i == 0 else ("flash" if role == "impact" else "cut"),
            transition_duration=0.12 if role == "impact" else 0.0,
            on_twos=role in ("impact", "dash", "clash"),
        ))
    return shots


def _sfx_alias(kind: str) -> str:
    return {
        "heavy_punch": "heavy_impact",
        "sword_clash": "clang",
        "anime_whoosh": "whoosh",
        "ground_shatter": "rumble",
        "explosion": "explosion",
        "lightning_crackle": "electric",
    }.get(kind, kind)


def choreograph_project(project: StoryboardProject, beats: int | None = None) -> StoryboardProject:
    """Fill ``project.shots`` from panels."""
    shots: list[ShotSpec] = []
    for p in project.panels:
        if not p.animate and p.mood == "calm":
            shots.extend(expand_panel(p, project.intensity, beats=1))
        else:
            shots.extend(expand_panel(p, project.intensity, beats=beats))
    project.shots = shots
    return project
