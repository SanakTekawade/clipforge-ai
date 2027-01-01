from __future__ import annotations

import re
from pathlib import Path
from typing import Any

STOPWORDS = {
    "the", "and", "that", "have", "for", "not", "with", "you", "this", "but",
    "his", "from", "they", "say", "her", "she", "will", "one", "all", "would",
    "there", "their", "what", "out", "about", "who", "get", "which", "when",
    "make", "can", "like", "time", "just", "him", "know", "take", "into",
    "your", "some", "could", "them", "see", "other", "than", "then", "now",
    "only", "come", "its", "over", "think", "also", "back", "after", "use",
    "two", "how", "our", "way", "even", "want", "because", "any", "these",
    "been", "were", "was", "are", "is", "it", "to", "of", "in", "on", "at",
}

POWER_WORDS = {
    "secret", "never", "always", "million", "billion", "money", "rich", "wealth",
    "truth", "crazy", "shocking", "mistake", "stop", "worst", "best", "viral",
    "love", "hate", "fear", "broke", "success", "failed", "insane", "unbelievable",
    "exactly", "biggest", "actually", "literally", "real", "power", "free", "fast",
    "scared", "cried", "laughed", "exposed", "banned", "hidden", "first", "last",
}


def _hex_to_ass_color(hex_color: str, alpha: int = 0) -> str:
    c = (hex_color or "#FFFFFF").strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        c = "FFFFFF"
    r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    return f"&H{alpha:02X}{b:02X}{g:02X}{r:02X}"


def _format_ass_time(sec: float) -> str:
    sec = max(0.0, sec)
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    cs = int(round((sec - int(sec)) * 100))
    if cs >= 100:
        cs = 0
        s += 1
        if s >= 60:
            s = 0
            m += 1
            if m >= 60:
                m = 0
                h += 1
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _escape_ass(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def _is_keyword(word: str, hook_words: set[str]) -> bool:
    clean = re.sub(r"[^a-zA-Z0-9$%]", "", word).lower()
    if not clean:
        return False
    if any(ch.isdigit() for ch in clean) or "$" in word or "%" in word:
        return True
    if clean in POWER_WORDS:
        return True
    if len(clean) >= 5 and clean not in STOPWORDS and clean in hook_words:
        return True
    return False


def remap_words_to_segments(
    words: list[dict[str, Any]],
    keep_segments: list[tuple[float, float]],
) -> list[dict[str, Any]]:
    """Remap word timestamps from original video timeline onto concatenated keep_segments timeline."""
    remapped: list[dict[str, Any]] = []
    offset = 0.0
    for seg_start, seg_end in keep_segments:
        seg_len = max(0.0, seg_end - seg_start)
        for w in words:
            ws, we = float(w["start"]), float(w["end"])
            if we <= seg_start or ws >= seg_end:
                continue
            new_s = max(0.0, ws - seg_start) + offset
            new_e = min(seg_len, we - seg_start) + offset
            if new_e - new_s >= 0.03:
                remapped.append(
                    {
                        "word": w["word"],
                        "start": round(new_s, 3),
                        "end": round(new_e, 3),
                    }
                )
        offset += seg_len
    return remapped


def _group_words(words: list[dict[str, Any]], max_per_line: int = 3) -> list[list[dict[str, Any]]]:
    groups: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    for w in words:
        text = str(w.get("word", "")).strip()
        if not text:
            continue
        if current:
            gap = float(w["start"]) - float(current[-1]["end"])
            prev_text = str(current[-1]["word"]).strip()
            total_chars = sum(len(str(x["word"])) for x in current) + len(text)
            if (
                len(current) >= max_per_line
                or gap > 0.45
                or prev_text.endswith((".", "!", "?", ";"))
                or total_chars > 24
            ):
                groups.append(current)
                current = []
        current.append({**w, "word": text})
    if current:
        groups.append(current)
    return groups


def generate_ass_subtitles(
    words: list[dict[str, Any]],
    output_path: Path,
    play_res_x: int = 1080,
    play_res_y: int = 1920,
    style: dict[str, Any] | None = None,
    hook_text: str = "",
) -> Path | None:
    if not words:
        return None

    cfg = {
        "enabled": True,
        "font": "Arial Black",
        "font_size": 58,
        "primary_color": "#FFFFFF",
        "highlight_color": "#A855F7",
        "keyword_color": "#FACC15",
        "outline_color": "#000000",
        "outline_width": 4,
        "shadow_size": 2,
        "bg_box": False,
        "bg_opacity": 55,
        "uppercase": True,
        "position": "auto",
        "position_pct": 78,
        "x_pct": 50,
        "words_per_line": 3,
        "highlight_keywords": True,
    }
    if style:
        cfg.update(style)

    if not cfg.get("enabled", True):
        return None

    # Scale font size proportionally to canvas height
    base_scale = play_res_y / 1920.0
    if play_res_x > play_res_y:
        base_scale = play_res_y / 1080.0 * 0.85
    elif play_res_x == play_res_y:
        base_scale = play_res_y / 1080.0 * 0.78

    font_size = max(22, int(round(float(cfg.get("font_size", 58)) * base_scale)))
    raw_outline = float(cfg.get("outline_width", max(2, int(round(font_size * 0.08)))))
    outline_w = max(0, min(12, int(round(raw_outline * (base_scale if raw_outline > 2 else 1.0)))))
    raw_shadow = float(cfg.get("shadow_size", max(1, int(round(font_size * 0.05)))))
    shadow_w = max(0, min(10, int(round(raw_shadow))))

    primary_ass = _hex_to_ass_color(str(cfg.get("primary_color", "#FFFFFF")))
    highlight_ass = _hex_to_ass_color(str(cfg.get("highlight_color", "#A855F7")))
    keyword_ass = _hex_to_ass_color(str(cfg.get("keyword_color", "#FACC15")))
    outline_ass = _hex_to_ass_color(str(cfg.get("outline_color", "#000000")))

    # ASS alpha: 0x00 = opaque, 0xFF = fully transparent
    bg_opacity = max(0.0, min(100.0, float(cfg.get("bg_opacity", 55 if cfg.get("bg_box") else 0))))
    use_bg = bool(cfg.get("bg_box")) or bg_opacity > 5.0 and "bg_opacity" in (style or {}) and bool(cfg.get("bg_box", False))
    ass_bg_alpha = int(round((1.0 - (bg_opacity / 100.0)) * 255))
    back_ass = _hex_to_ass_color("#000000", alpha=ass_bg_alpha if use_bg else 0xAA)
    border_style = 3 if use_bg else 1

    # Position mapping (safe area avoids bottom & right social UI buttons)
    pos = str(cfg.get("position", "bottom")).lower()
    if pos == "top":
        pos_pct = 18.0
    elif pos == "lower_middle":
        pos_pct = 66.0
    elif pos == "middle":
        pos_pct = 50.0
    elif pos == "custom":
        pos_pct = max(10.0, min(90.0, float(cfg.get("position_pct", 78))))
    elif pos == "auto":
        pos_pct = max(12.0, min(86.0, float(cfg.get("position_pct", 76))))
    else:
        pos_pct = max(12.0, min(86.0, float(cfg.get("position_pct", 78))))
    x_pct = max(18.0, min(82.0, float(cfg.get("x_pct", 50))))
    y_pos = int(round(play_res_y * (pos_pct / 100.0)))
    x_pos = int(round(play_res_x * (x_pct / 100.0)))

    font_name = str(cfg.get("font", "Arial Black")).replace(",", "")
    uppercase = bool(cfg.get("uppercase", True))
    max_words = max(1, min(6, int(cfg.get("words_per_line", 3))))
    hl_keywords = bool(cfg.get("highlight_keywords", True))

    hook_words = {
        re.sub(r"[^a-zA-Z0-9]", "", tok).lower()
        for tok in (hook_text or "").split()
        if len(tok) >= 5
    }

    margin_lr = max(30, int(round(play_res_x * 0.06)))

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {play_res_x}
PlayResY: {play_res_y}
ScaledBorderAndShadow: yes
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},{font_size},{primary_ass},{highlight_ass},{outline_ass},{back_ass},-1,0,0,0,100,100,1,0,{border_style},{outline_w},{shadow_w},5,{margin_lr},{margin_lr},20,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    events: list[str] = []
    groups = _group_words(words, max_per_line=max_words)
    for g in groups:
        for active_idx, active_w in enumerate(g):
            w_start = float(active_w["start"])
            if active_idx + 1 < len(g):
                w_end = max(w_start + 0.08, float(g[active_idx + 1]["start"]))
            else:
                w_end = max(w_start + 0.14, float(active_w["end"]) + 0.06)

            parts: list[str] = []
            for j, item in enumerate(g):
                txt = item["word"].upper() if uppercase else item["word"]
                txt = _escape_ass(txt)
                if j == active_idx:
                    parts.append(
                        f"{{\\c{highlight_ass}\\fscx110\\fscy110\\t(0,80,\\fscx100\\fscy100)}}{txt}{{\\c{primary_ass}\\fscx100\\fscy100}}"
                    )
                elif hl_keywords and _is_keyword(item["word"], hook_words):
                    parts.append(f"{{\\c{keyword_ass}}}{txt}{{\\c{primary_ass}}}")
                else:
                    parts.append(txt)

            line_text = f"{{\\pos({x_pos},{y_pos})\\an5}}" + " ".join(parts)
            events.append(
                f"Dialogue: 0,{_format_ass_time(w_start)},{_format_ass_time(w_end)},Default,,0,0,0,,{line_text}"
            )

    if not events:
        return None

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return output_path


def escape_ffmpeg_filter_path(path: Path) -> str:
    """Escape a Windows or POSIX file path for FFmpeg's ass/subtitles filter."""
    s = str(path.resolve()).replace("\\", "/")
    s = s.replace(":", r"\:")
    s = s.replace("'", r"\'")
    return s
