from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np

from .config import detect_hardware, find_ffmpeg
from .subtitles import escape_ffmpeg_filter_path, generate_ass_subtitles, remap_words_to_segments
from .video_processor import (
    _run_ffmpeg_cancelable,
    detect_keep_segments,
    extract_thumbnail,
    get_encoder_args,
    get_video_info,
)

logger = logging.getLogger(__name__)

DEFAULT_GAMING_SETTINGS: dict[str, Any] = {
    "auto_detect_facecam": True,
    "auto_track_gameplay": True,
    "facecam_position": "top",  # "top" | "bottom"
    "facecam_size_pct": 30,  # 25 - 45 (default 30% top / 70% bottom)
    "gameplay_size_pct": 70,  # 100 - facecam_size_pct
    "manual_facecam_corner": "auto",  # auto | top-left | top-right | bottom-left | bottom-right | custom
    "manual_facecam_box": None,  # optional {"x":0..1,"y":0..1,"w":0..1,"h":0..1}
    "gameplay_crop_x": 0.5,  # optional manual horizontal offset 0..1
    "gameplay_crop_y": 0.5,  # optional manual vertical offset 0..1
    "subtitle_position": "auto",  # auto | bottom | lower_middle | top | custom
    "action_detection": True,
    "reaction_detection": True,
    "smart_viral_selection": True,
    "auto_reframing": True,
    "animated_captions": True,
    "preview_before_export": True,
}


def normalize_gaming_settings(raw: dict[str, Any] | None) -> dict[str, Any]:
    cfg = dict(DEFAULT_GAMING_SETTINGS)
    if isinstance(raw, dict):
        for k in DEFAULT_GAMING_SETTINGS:
            if k in raw:
                cfg[k] = raw[k]
    pos = str(cfg.get("facecam_position", "top")).lower()
    cfg["facecam_position"] = "bottom" if pos == "bottom" else "top"
    cam_pct = max(25, min(45, int(round(float(cfg.get("facecam_size_pct", 30))))))
    cfg["facecam_size_pct"] = cam_pct
    cfg["gameplay_size_pct"] = 100 - cam_pct
    corner = str(cfg.get("manual_facecam_corner", "auto")).lower()
    if corner not in ("auto", "top-left", "top-right", "bottom-left", "bottom-right", "custom"):
        corner = "auto"
    cfg["manual_facecam_corner"] = corner
    sub_pos = str(cfg.get("subtitle_position", "auto")).lower()
    if sub_pos not in ("auto", "bottom", "lower_middle", "top", "custom"):
        sub_pos = "auto"
    cfg["subtitle_position"] = sub_pos
    cfg["gameplay_crop_x"] = max(0.0, min(1.0, float(cfg.get("gameplay_crop_x", 0.5))))
    cfg["gameplay_crop_y"] = max(0.0, min(1.0, float(cfg.get("gameplay_crop_y", 0.5))))
    return cfg


def resolve_manual_facecam_box(
    gaming_settings: dict[str, Any],
    src_w: int,
    src_h: int,
) -> dict[str, Any] | None:
    """Convert a manual corner preset or custom normalized box into pixel coordinates."""
    gcfg = normalize_gaming_settings(gaming_settings)
    corner = gcfg["manual_facecam_corner"]
    if corner == "auto":
        return None

    if corner == "custom" and isinstance(gcfg.get("manual_facecam_box"), dict):
        mb = gcfg["manual_facecam_box"]
        x = max(0.0, min(0.9, float(mb.get("x", 0.02))))
        y = max(0.0, min(0.9, float(mb.get("y", 0.02))))
        w = max(0.1, min(1.0 - x, float(mb.get("w", 0.25))))
        h = max(0.1, min(1.0 - y, float(mb.get("h", 0.28))))
        return {
            "x": (int(round(x * src_w)) // 2) * 2,
            "y": (int(round(y * src_h)) // 2) * 2,
            "w": max(80, (int(round(w * src_w)) // 2) * 2),
            "h": max(60, (int(round(h * src_h)) // 2) * 2),
            "corner": "custom",
            "confidence": 1.0,
            "layout_changed": False,
        }

    bw = (int(round(src_w * 0.26)) // 2) * 2
    bh = (int(round(src_h * 0.29)) // 2) * 2
    pad_x = (int(round(src_w * 0.02)) // 2) * 2
    pad_y = (int(round(src_h * 0.03)) // 2) * 2
    coords = {
        "top-left": (pad_x, pad_y),
        "top-right": (max(0, src_w - bw - pad_x), pad_y),
        "bottom-left": (pad_x, max(0, src_h - bh - pad_y)),
        "bottom-right": (max(0, src_w - bw - pad_x), max(0, src_h - bh - pad_y)),
    }
    bx, by = coords.get(corner, (pad_x, pad_y))
    return {
        "x": bx,
        "y": by,
        "w": bw,
        "h": bh,
        "corner": corner,
        "confidence": 1.0,
        "layout_changed": False,
    }


def choose_safe_gaming_subtitle_pct(
    video_path: Path,
    start_sec: float,
    end_sec: float,
    facecam_pos: str,
    cam_pct: int,
    sub_position: str = "auto",
    custom_pct: float | None = None,
) -> float:
    """
    Pick an optimal subtitle vertical position (%) inside the GAMEPLAY section:
      - NEVER overlaps the streamer's facecam.
      - NEVER sits dead-center across the primary gameplay action.
      - Avoids the bottom ~16% Shorts/Reels UI buttons & bottom HUD.
      - In 'auto' mode, samples a few frames to pick the least-busy safe band.
    """
    mode = (sub_position or "auto").lower()
    if mode == "custom" and custom_pct is not None:
        return max(12.0, min(88.0, float(custom_pct)))

    if facecam_pos == "top":
        # Gameplay occupies [cam_pct, 100]; safe lower gameplay zone is [64..82]
        min_safe = max(cam_pct + 18.0, 56.0)
        if mode == "top":
            return max(cam_pct + 6.0, 38.0)
        if mode == "lower_middle":
            return max(min_safe, 68.0)
        if mode == "bottom":
            return 81.0
        candidates = [75.0, 79.0, 69.0]
    else:
        # Facecam occupies bottom [100-cam_pct, 100]; gameplay is top [0, 100-cam_pct]
        game_end = 100.0 - cam_pct
        if mode == "top":
            return 16.0
        if mode == "lower_middle":
            return max(34.0, game_end - 18.0)
        if mode == "bottom":
            return max(34.0, game_end - 9.0)
        candidates = [max(34.0, game_end - 11.0), max(34.0, game_end - 18.0), max(30.0, game_end - 25.0)]

    # Auto mode: sample 5 representative frames and measure edge/motion busyness per band
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return candidates[0]
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        times = np.linspace(start_sec, max(start_sec, end_sec - 0.2), 5)
        scores = {c: 0.0 for c in candidates}
        valid = 0
        for t in times:
            fidx = int(round(float(t) * fps))
            if total_frames > 0:
                fidx = max(0, min(total_frames - 1, fidx))
            cap.set(cv2.CAP_PROP_POS_FRAMES, fidx)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            valid += 1
            small = cv2.resize(frame, (180, 320))
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            edges = cv2.Canny(gray, 80, 160)
            for c_pct in candidates:
                y0 = max(0, int((c_pct - 4.0) / 100.0 * 320))
                y1 = min(320, int((c_pct + 4.0) / 100.0 * 320))
                # Focus on horizontal center safe area [18%..82%]
                band = edges[y0:y1, 32:148]
                if band.size > 0:
                    scores[c_pct] += float(band.mean())
        if valid == 0:
            return candidates[0]
        # Slight preference for lower gameplay (candidates[0]) unless another band is noticeably cleaner
        best_c = min(candidates, key=lambda c: scores[c] + (0.0 if c == candidates[0] else 2.5))
        return round(best_c, 1)
    except Exception:
        return candidates[0]
    finally:
        cap.release()


def _corner_name(cx: float, cy: float) -> str:
    if cx < 0.36 and cy < 0.44:
        return "top-left"
    if cx > 0.64 and cy < 0.44:
        return "top-right"
    if cx < 0.36 and cy > 0.56:
        return "bottom-left"
    if cx > 0.64 and cy > 0.56:
        return "bottom-right"
    if cx < 0.30:
        return "mid-left"
    if cx > 0.70:
        return "mid-right"
    return "center"


def _snap_to_overlay_border(
    frames_gray: list[np.ndarray],
    med_fx: float,
    med_fy: float,
    med_fw: float,
    med_fh: float,
    src_w: int,
    src_h: int,
) -> tuple[int, int, int, int]:
    """
    Estimate the true rectangular overlay boundary around a detected facecam face
    using temporally persistent Canny/Sobel edges (ignores moving gameplay edges).
    Falls back cleanly to natural 16:9 webcam padding around the streamer's face.
    """
    # Natural webcam box fallback centered around face (slightly lower to include shoulders/mic)
    est_w = min(src_w * 0.38, max(src_w * 0.16, med_fw * 3.1))
    est_h = min(src_h * 0.42, max(src_h * 0.16, est_w * (9.0 / 16.0)))
    cx = med_fx + med_fw / 2.0
    cy = med_fy + med_fh * 0.62

    def _clamp_box(x: float, y: float, w: float, h: float) -> tuple[int, int, int, int]:
        w = max(80.0, min(float(src_w), w))
        h = max(60.0, min(float(src_h), h))
        x = max(0.0, min(float(src_w) - w, x))
        y = max(0.0, min(float(src_h) - h, y))
        return (
            (int(round(x)) // 2) * 2,
            (int(round(y)) // 2) * 2,
            max(2, (int(round(w)) // 2) * 2),
            max(2, (int(round(h)) // 2) * 2),
        )

    fallback = _clamp_box(cx - est_w / 2.0, cy - est_h / 2.0, est_w, est_h)
    if len(frames_gray) < 4:
        return fallback

    try:
        # Compute temporal median frame so only STATIC overlay borders survive
        stack = np.stack([cv2.resize(g, (320, 180)) for g in frames_gray[:12]], axis=0)
        med = np.median(stack, axis=0).astype(np.uint8)
        gx = np.abs(cv2.Sobel(med, cv2.CV_32F, 1, 0, ksize=3))
        gy = np.abs(cv2.Sobel(med, cv2.CV_32F, 0, 1, ksize=3))

        sx = 320.0 / src_w
        sy = 180.0 / src_h
        fx0, fy0 = fallback[0] * sx, fallback[1] * sy
        fx1, fy1 = (fallback[0] + fallback[2]) * sx, (fallback[1] + fallback[3]) * sy

        # Search modest bands around estimated edges for crisp persistent border lines
        band = 14
        rx_min, rx_max = max(0, int(fx0 - band)), min(319, int(fx0 + band))
        ry_min, ry_max = max(0, int(fy0 - band)), min(179, int(fy0 + band))
        rx2_min, rx2_max = max(0, int(fx1 - band)), min(319, int(fx1 + band))
        ry2_min, ry2_max = max(0, int(fy1 - band)), min(179, int(fy1 + band))

        # Only accept snapped edge if peak gradient is significantly stronger than band average
        v_slice_l = gx[max(0, int(fy0)):min(180, int(fy1)), rx_min:rx_max + 1].mean(axis=0)
        v_slice_r = gx[max(0, int(fy0)):min(180, int(fy1)), rx2_min:rx2_max + 1].mean(axis=0)
        h_slice_t = gy[ry_min:ry_max + 1, max(0, int(fx0)):min(320, int(fx1))].mean(axis=1)
        h_slice_b = gy[ry2_min:ry2_max + 1, max(0, int(fx0)):min(320, int(fx1))].mean(axis=1)

        bx0, by0, bx1, by1 = fx0, fy0, fx1, fy1
        if v_slice_l.size > 0 and v_slice_l.max() > max(18.0, v_slice_l.mean() * 1.9):
            bx0 = float(rx_min + int(np.argmax(v_slice_l)))
        elif fx0 < 12:
            bx0 = 0.0
        if v_slice_r.size > 0 and v_slice_r.max() > max(18.0, v_slice_r.mean() * 1.9):
            bx1 = float(rx2_min + int(np.argmax(v_slice_r)))
        elif fx1 > 308:
            bx1 = 320.0
        if h_slice_t.size > 0 and h_slice_t.max() > max(18.0, h_slice_t.mean() * 1.9):
            by0 = float(ry_min + int(np.argmax(h_slice_t)))
        elif fy0 < 10:
            by0 = 0.0
        if h_slice_b.size > 0 and h_slice_b.max() > max(18.0, h_slice_b.mean() * 1.9):
            by1 = float(ry2_min + int(np.argmax(h_slice_b)))
        elif fy1 > 170:
            by1 = 180.0

        nw = (bx1 - bx0) / sx
        nh = (by1 - by0) / sy
        # Sanity bounds so we never collapse too small or grab half the screen
        if src_w * 0.14 <= nw <= src_w * 0.44 and src_h * 0.14 <= nh <= src_h * 0.46:
            aspect = nw / max(1.0, nh)
            if 0.85 <= aspect <= 2.2:
                return _clamp_box(bx0 / sx, by0 / sy, nw, nh)
    except Exception as exc:
        logger.debug("Border snap fallback: %s", exc)

    return fallback


def detect_facecam_region(
    video_path: Path,
    start_sec: float,
    end_sec: float,
    max_samples: int = 18,
) -> dict[str, Any] | None:
    """
    Detect a persistent streamer facecam overlay in ANY corner or side edge of a gaming video.
    Distinguishes real facecams from in-game characters using:
      1. Corner/edge spatial prior (ignores transient center-screen game characters).
      2. Temporal persistence clustering (real facecam stays locked in one region across frames).
      3. Static overlay border snapping (Sobel temporal median).
    Returns {"x", "y", "w", "h", "corner", "confidence", "layout_changed"} or None if no facecam found.
    """
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return None

    try:
        src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if src_w <= 0 or src_h <= 0:
            return None

        cascade_dir = cv2.data.haarcascades
        frontal = cv2.CascadeClassifier(cascade_dir + "haarcascade_frontalface_default.xml")
        profile_p = cascade_dir + "haarcascade_profileface.xml"
        profile = cv2.CascadeClassifier(profile_p) if Path(profile_p).exists() else None
        if frontal.empty():
            logger.warning("OpenCV frontal Haar cascade missing")
            return None

        dur = max(0.5, end_sec - start_sec)
        n_samples = max(4, min(max_samples, int(round(dur * 1.2))))
        times = np.linspace(start_sec, max(start_sec, end_sec - 0.1), n_samples)

        detections: list[dict[str, Any]] = []
        frames_gray: list[np.ndarray] = []

        scale = min(1.0, 640.0 / float(src_w))
        dw = int(round(src_w * scale))
        dh = int(round(src_h * scale))

        for t in times:
            fidx = int(round(float(t) * fps))
            if total_frames > 0:
                fidx = max(0, min(total_frames - 1, fidx))
            cap.set(cv2.CAP_PROP_POS_FRAMES, fidx)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue

            small = cv2.resize(frame, (dw, dh)) if scale < 1.0 else frame
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            frames_gray.append(gray)

            faces = frontal.detectMultiScale(
                gray,
                scaleFactor=1.15,
                minNeighbors=4,
                minSize=(max(18, dw // 28), max(18, dh // 24)),
                maxSize=(int(dw * 0.28), int(dh * 0.40)),
            )
            if len(faces) == 0 and profile is not None:
                faces = profile.detectMultiScale(
                    gray,
                    scaleFactor=1.15,
                    minNeighbors=4,
                    minSize=(max(18, dw // 28), max(18, dh // 24)),
                    maxSize=(int(dw * 0.28), int(dh * 0.40)),
                )

            for (fx, fy, fw, fh) in faces:
                cx_n = (fx + fw / 2.0) / dw
                cy_n = (fy + fh / 2.0) / dh
                corner = _corner_name(cx_n, cy_n)
                # Reject center-screen detections (almost always in-game characters)
                if corner == "center":
                    continue
                detections.append(
                    {
                        "t": float(t),
                        "fx": float(fx) / scale,
                        "fy": float(fy) / scale,
                        "fw": float(fw) / scale,
                        "fh": float(fh) / scale,
                        "cx_n": cx_n,
                        "cy_n": cy_n,
                        "corner": corner,
                    }
                )

        if not frames_gray or not detections:
            return None

        # Cluster detections by spatial proximity (tolerance = 9% of frame width/height)
        clusters: list[list[dict[str, Any]]] = []
        for d in detections:
            placed = False
            for cl in clusters:
                ref_cx = np.mean([x["cx_n"] for x in cl])
                ref_cy = np.mean([x["cy_n"] for x in cl])
                if abs(d["cx_n"] - ref_cx) < 0.09 and abs(d["cy_n"] - ref_cy) < 0.11:
                    cl.append(d)
                    placed = True
                    break
            if not placed:
                clusters.append([d])

        # Score clusters by temporal persistence + corner/edge stability + low position variance
        n_frames = max(1, len(frames_gray))
        best_cluster: list[dict[str, Any]] | None = None
        best_score = 0.0
        for cl in clusters:
            unique_ts = len({round(x["t"], 1) for x in cl})
            persistence = unique_ts / float(n_frames)
            std_pos = float(np.std([x["cx_n"] for x in cl]) + np.std([x["cy_n"] for x in cl]))
            corner = cl[0]["corner"]
            corner_bonus = 1.25 if corner in ("top-left", "top-right", "bottom-left", "bottom-right") else 0.95
            stability = max(0.2, 1.0 - std_pos * 4.0)
            score = persistence * corner_bonus * stability
            if score > best_score:
                best_score = score
                best_cluster = cl

        if not best_cluster:
            return None

        unique_hits = len({round(x["t"], 1) for x in best_cluster})
        persistence = unique_hits / float(n_frames)
        # Require persistent appearance (>= 25% of frames and at least 2 distinct frames)
        if unique_hits < 2 or persistence < 0.25:
            logger.info("Gaming mode: no persistent facecam found (best persistence=%.2f, hits=%d)", persistence, unique_hits)
            return None

        # Detect possible layout change (e.g., facecam switched corners mid-clip)
        layout_changed = False
        if len(clusters) >= 2:
            sorted_cl = sorted(clusters, key=len, reverse=True)
            second_hits = len({round(x["t"], 1) for x in sorted_cl[1]})
            if second_hits >= 3 and sorted_cl[1][0]["corner"] != sorted_cl[0][0]["corner"]:
                layout_changed = True

        med_fx = float(np.median([x["fx"] for x in best_cluster]))
        med_fy = float(np.median([x["fy"] for x in best_cluster]))
        med_fw = float(np.median([x["fw"] for x in best_cluster]))
        med_fh = float(np.median([x["fh"] for x in best_cluster]))

        bx, by, bw, bh = _snap_to_overlay_border(frames_gray, med_fx, med_fy, med_fw, med_fh, src_w, src_h)
        corner_label = _corner_name((bx + bw / 2.0) / src_w, (by + bh / 2.0) / src_h)
        confidence = round(min(1.0, persistence * 1.15), 2)

        return {
            "x": bx,
            "y": by,
            "w": bw,
            "h": bh,
            "corner": corner_label,
            "confidence": confidence,
            "layout_changed": layout_changed,
            "hits": unique_hits,
            "samples": n_frames,
        }
    except Exception as exc:
        logger.warning("Facecam detection error: %s", exc)
        return None
    finally:
        cap.release()


def track_gameplay_action_x(
    video_path: Path,
    start_sec: float,
    end_sec: float,
    facecam_box: dict[str, Any] | None,
    src_w: int,
    src_h: int,
    crop_w: int,
    sample_fps: float = 2.0,
    max_samples: int = 60,
) -> str:
    """
    Intelligently track gameplay action horizontally using motion-energy saliency
    while masking out the streamer's facecam region and applying strong smoothing
    to eliminate jitter and sudden camera swings.
    Returns an FFmpeg crop `x` expression string.
    """
    max_x = max(0, src_w - crop_w)
    if max_x <= 12:
        return "0"

    default_x = max_x // 2
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return str(default_x)

    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        dur = max(0.5, end_sec - start_sec)
        num_samples = max(3, min(max_samples, int(round(dur * sample_fps))))
        step = dur / max(1, num_samples - 1)

        sw, sh = 320, 180
        sx = sw / float(src_w)
        sy = sh / float(src_h)

        # Build spatial weight mask: center-gameplay prior + zero out facecam box + trim top/bottom HUD edges
        y_grid, x_grid = np.mgrid[0:sh, 0:sw]
        center_prior = 1.0 - 0.55 * np.abs((x_grid / float(sw)) - 0.5) * 2.0
        vert_prior = np.where((y_grid > sh * 0.14) & (y_grid < sh * 0.88), 1.0, 0.25)
        weight_mask = (center_prior * vert_prior).astype(np.float32)

        if facecam_box:
            fx0 = max(0, int(facecam_box["x"] * sx))
            fy0 = max(0, int(facecam_box["y"] * sy))
            fx1 = min(sw, int((facecam_box["x"] + facecam_box["w"]) * sx))
            fy1 = min(sh, int((facecam_box["y"] + facecam_box["h"]) * sy))
            weight_mask[fy0:fy1, fx0:fx1] = 0.0

        prev_gray: np.ndarray | None = None
        raw_pts: list[tuple[float, float]] = []

        for i in range(num_samples):
            rel_t = min(dur, i * step)
            abs_t = start_sec + rel_t
            fidx = int(round(abs_t * fps))
            if total_frames > 0:
                fidx = max(0, min(total_frames - 1, fidx))
            cap.set(cv2.CAP_PROP_POS_FRAMES, fidx)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue

            small = cv2.resize(frame, (sw, sh))
            gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 0)

            if prev_gray is None:
                prev_gray = gray
                raw_pts.append((rel_t, 0.5))
                continue

            diff = cv2.absdiff(gray, prev_gray).astype(np.float32)
            # Suppress faint compression noise
            diff = np.where(diff > 10.0, diff, 0.0)
            saliency = diff * weight_mask
            prev_gray = gray

            col_energy = saliency.sum(axis=0)
            total_energy = float(col_energy.sum())
            if total_energy > 250.0:
                cx_norm = float(np.dot(col_energy, np.arange(sw)) / total_energy) / float(sw)
                # Blend softly with gameplay center so camera never hunts empty corners
                cx_norm = cx_norm * 0.72 + 0.5 * 0.28
                cx_norm = max(0.22, min(0.78, cx_norm))
            else:
                cx_norm = raw_pts[-1][1] if raw_pts else 0.5

            raw_pts.append((rel_t, cx_norm))

        if len(raw_pts) < 2:
            return str(default_x)

        # Heavy smoothing + deadzone damping for stable, non-jittery creator framing
        ema = raw_pts[0][1]
        alpha = 0.20
        deadzone = 0.055
        smoothed: list[tuple[float, float]] = []
        for rt, cx_n in raw_pts:
            if abs(cx_n - ema) > deadzone:
                ema = ema + alpha * (cx_n - ema)
            smoothed.append((round(rt, 2), round(ema, 4)))

        if len(smoothed) > 12:
            idxs = np.linspace(0, len(smoothed) - 1, 12, dtype=int)
            smoothed = [smoothed[k] for k in idxs]

        def _cx_to_x(cx_n: float) -> int:
            return int(round(max(0.0, min(float(max_x), cx_n * src_w - crop_w / 2.0))))

        xs = [(t, _cx_to_x(c)) for t, c in smoothed]
        vals = [x for _, x in xs]
        if max(vals) - min(vals) < 28:
            return str(int(round(sum(vals) / len(vals))))

        expr = str(xs[-1][1])
        for i in range(len(xs) - 2, -1, -1):
            t0, x0 = xs[i]
            t1, x1 = xs[i + 1]
            dt = max(0.05, t1 - t0)
            seg_expr = str(x0) if x0 == x1 else f"({x0}+({x1 - x0})*(t-{t0:.2f})/{dt:.2f})"
            expr = f"if(lt(t,{t1:.2f}),{seg_expr},{expr})"
        return f"clip({expr},0,{max_x})"
    except Exception as exc:
        logger.warning("Gameplay tracking fallback to center: %s", exc)
        return str(default_x)
    finally:
        cap.release()


def render_gaming_clip(
    source_path: Path,
    output_path: Path,
    thumbnail_path: Path,
    start_sec: float,
    end_sec: float,
    facecam_box: dict[str, Any],
    gaming_settings: dict[str, Any] | None = None,
    quality: str = "1080p",
    silence_removal: bool = False,
    words: list[dict[str, Any]] | None = None,
    subtitle_style: dict[str, Any] | None = None,
    hook_text: str = "",
    use_gpu: bool = True,
    render_preset: str = "balanced",
    video_info: dict[str, Any] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    progress_cb: Callable[[float, str, float], None] | None = None,
) -> dict[str, Any]:
    """
    Render a professional 9:16 vertical gaming split-screen Short:
      - Top 30-35% (configurable): Streamer facecam (cropped cleanly, natural aspect, no black bars)
      - Bottom 65-70% (configurable): Main gameplay with intelligent action tracking
      - Captions positioned cleanly away from the streamer's face & HUD
    """
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("FFmpeg is not installed.")

    hw = detect_hardware()
    gcfg = normalize_gaming_settings(gaming_settings)
    info = video_info or get_video_info(source_path)
    src_w = int(info.get("width") or 1920)
    src_h = int(info.get("height") or 1080)
    has_audio = bool(info.get("has_audio", True))

    start_sec = max(0.0, float(start_sec))
    end_sec = min(float(info.get("duration") or end_sec), float(end_sec))
    clip_len = max(0.5, end_sec - start_sec)

    # Output canvas dimensions (default 1080x1920 full HD vertical)
    q = (quality or "1080p").lower()
    if q == "720p":
        tw, th = 720, 1280
    elif q == "4k":
        tw, th = 2160, 3840
    else:
        tw, th = 1080, 1920

    cam_pct = int(gcfg["facecam_size_pct"])
    cam_h = max(120, (int(round(th * (cam_pct / 100.0))) // 2) * 2)
    game_h = max(200, ((th - cam_h) // 2) * 2)
    # Fix any 2px rounding remainder
    if cam_h + game_h != th:
        game_h = th - cam_h

    facecam_pos = gcfg["facecam_position"]
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # 1. Optional silence removal
    keep_segments: list[tuple[float, float]] = [(0.0, clip_len)]
    applied_silence_removal = False
    if silence_removal and has_audio:
        detected = detect_keep_segments(source_path, start_sec, end_sec)
        if len(detected) > 1 or (detected and (detected[0][1] - detected[0][0]) < clip_len - 0.5):
            keep_segments = detected
            applied_silence_removal = True
    final_duration = sum(e - s for s, e in keep_segments)

    # 2. Safe-zone animated captions (FIXED: lower portion of gameplay, NEVER over streamer face!)
    ass_path: Path | None = None
    sub_cfg = dict(subtitle_style or {})
    if "enabled" in sub_cfg and not sub_cfg["enabled"]:
        sub_cfg["enabled"] = False
    elif not gcfg.get("animated_captions", True):
        sub_cfg["enabled"] = False

    sub_mode = str(sub_cfg.get("position") or gcfg.get("subtitle_position") or "auto").lower()
    safe_pct = choose_safe_gaming_subtitle_pct(
        video_path=source_path,
        start_sec=start_sec,
        end_sec=end_sec,
        facecam_pos=facecam_pos,
        cam_pct=cam_pct,
        sub_position=sub_mode,
        custom_pct=sub_cfg.get("position_pct"),
    )
    sub_cfg["position"] = "custom"
    sub_cfg["position_pct"] = safe_pct
    sub_cfg["x_pct"] = max(20.0, min(80.0, float(sub_cfg.get("x_pct", 50.0))))

    if sub_cfg.get("enabled", True) and hw.get("libass_available") and words:
        rel_words = [
            {
                "word": w["word"],
                "start": max(0.0, float(w["start"]) - start_sec),
                "end": min(clip_len, float(w["end"]) - start_sec),
            }
            for w in words
            if float(w["end"]) > start_sec and float(w["start"]) < end_sec
        ]
        remapped = remap_words_to_segments(rel_words, keep_segments) if applied_silence_removal else rel_words
        if remapped:
            ass_path = generate_ass_subtitles(
                words=remapped,
                output_path=output_path.with_suffix(".ass"),
                play_res_x=tw,
                play_res_y=th,
                style=sub_cfg,
                hook_text=hook_text,
            )

    # 3. Build split-screen FFmpeg filtergraph
    filter_parts: list[str] = []
    if applied_silence_removal and len(keep_segments) > 1:
        v_labels, a_labels = [], []
        for idx, (ks, ke) in enumerate(keep_segments):
            filter_parts.append(f"[0:v]trim=start={ks:.3f}:end={ke:.3f},setpts=PTS-STARTPTS[sv{idx}]")
            v_labels.append(f"[sv{idx}]")
            if has_audio:
                filter_parts.append(f"[0:a]atrim=start={ks:.3f}:end={ke:.3f},asetpts=PTS-STARTPTS[sa{idx}]")
                a_labels.append(f"[sa{idx}]")
        if has_audio:
            interleaved = "".join(v_labels[i] + a_labels[i] for i in range(len(keep_segments)))
            filter_parts.append(f"{interleaved}concat=n={len(keep_segments)}:v=1:a=1[cv][ca]")
        else:
            filter_parts.append(f"{''.join(v_labels)}concat=n={len(keep_segments)}:v=1:a=0[cv]")
        v_in = "[cv]"
        a_in = "[ca]" if has_audio else None
    elif applied_silence_removal and len(keep_segments) == 1:
        ks, ke = keep_segments[0]
        filter_parts.append(f"[0:v]trim=start={ks:.3f}:end={ke:.3f},setpts=PTS-STARTPTS[cv]")
        v_in = "[cv]"
        if has_audio:
            filter_parts.append(f"[0:a]atrim=start={ks:.3f}:end={ke:.3f},asetpts=PTS-STARTPTS[ca]")
            a_in = "[ca]"
        else:
            a_in = None
    else:
        v_in = "[0:v]"
        a_in = "0:a?" if has_audio else None

    # Split into facecam + gameplay branches
    filter_parts.append(f"{v_in}split=2[fc_src][gp_src]")

    # Branch 1: Facecam crop (no distortion, no black bars — cover-scale + center crop)
    fx = max(0, min(src_w - 4, int(facecam_box["x"])))
    fy = max(0, min(src_h - 4, int(facecam_box["y"])))
    fw = max(4, min(src_w - fx, int(facecam_box["w"])))
    fh = max(4, min(src_h - fy, int(facecam_box["h"])))
    filter_parts.append(
        f"[fc_src]crop={fw}:{fh}:{fx}:{fy},"
        f"scale={tw}:{cam_h}:force_original_aspect_ratio=increase,"
        f"crop={tw}:{cam_h},setsar=1[cam]"
    )

    # Branch 2: Gameplay crop with intelligent action tracking
    target_game_ar = tw / float(game_h)
    src_ar = src_w / float(src_h) if src_h > 0 else 16.0 / 9.0
    if src_ar > target_game_ar:
        gp_h = src_h
        gp_w = max(2, min(src_w, (int(round(gp_h * target_game_ar)) // 2) * 2))
    else:
        gp_w = src_w
        gp_h = max(2, min(src_h, (int(round(gp_w / target_game_ar)) // 2) * 2))

    if gcfg.get("auto_track_gameplay", True) and src_w - gp_w > 16:
        gp_x_expr = track_gameplay_action_x(
            source_path, start_sec, end_sec, facecam_box, src_w, src_h, gp_w
        )
    else:
        manual_x = float(gcfg.get("gameplay_crop_x", 0.5))
        gp_x_expr = str(int(round(max(0, src_w - gp_w) * manual_x)))

    gp_x_esc = gp_x_expr.replace(",", r"\,")
    manual_y = float(gcfg.get("gameplay_crop_y", 0.5))
    gp_y = int(round(max(0, src_h - gp_h) * manual_y))
    filter_parts.append(
        f"[gp_src]crop={gp_w}:{gp_h}:x='{gp_x_esc}':y={gp_y},"
        f"scale={tw}:{game_h}:force_original_aspect_ratio=increase,"
        f"crop={tw}:{game_h},setsar=1[game]"
    )

    # Stack facecam & gameplay + sleek 4px separator line
    if facecam_pos == "bottom":
        filter_parts.append(
            f"[game][cam]vstack=inputs=2,"
            f"drawbox=x=0:y={game_h - 2}:w={tw}:h=4:color=#A855F7@0.75:t=fill[vsplit]"
        )
    else:
        filter_parts.append(
            f"[cam][game]vstack=inputs=2,"
            f"drawbox=x=0:y={cam_h - 2}:w={tw}:h=4:color=#A855F7@0.75:t=fill[vsplit]"
        )

    if ass_path and ass_path.exists():
        escaped_ass = escape_ffmpeg_filter_path(ass_path)
        filter_parts.append(f"[vsplit]ass='{escaped_ass}'[vout]")
    else:
        filter_parts.append("[vsplit]null[vout]")

    filter_complex = ";".join(filter_parts)

    nvenc = bool(use_gpu and hw.get("nvenc_available"))

    def _build_cmd(use_nvenc_flag: bool) -> tuple[list[str], str]:
        enc, enc_label = get_encoder_args(use_nvenc_flag, render_preset)
        c = [
            ffmpeg,
            "-y",
            "-ss",
            f"{start_sec:.3f}",
            "-t",
            f"{clip_len:.3f}",
            "-i",
            str(source_path),
            "-filter_complex",
            filter_complex,
            "-map",
            "[vout]",
        ]
        if a_in is not None:
            c.extend(["-map", a_in, "-c:a", "aac", "-b:a", "160k", "-ar", "48000"])
        else:
            c.append("-an")
        c.extend([*enc, "-movflags", "+faststart", str(output_path)])
        return c, enc_label

    cmd_main, enc_label = _build_cmd(nvenc)
    try:
        _run_ffmpeg_cancelable(
            cmd_main,
            cancel_check=cancel_check,
            total_duration=final_duration,
            progress_cb=(lambda p, eta: progress_cb(p, enc_label, eta)) if progress_cb else None,
        )
    except RuntimeError as exc:
        if str(exc) == "CANCELLED":
            raise
        if nvenc:
            logger.warning("Gaming NVENC failed (%s); falling back to libx264", exc)
            cmd_cpu, enc_label = _build_cmd(False)
            _run_ffmpeg_cancelable(
                cmd_cpu,
                cancel_check=cancel_check,
                total_duration=final_duration,
                progress_cb=(lambda p, eta: progress_cb(p, enc_label, eta)) if progress_cb else None,
            )
            nvenc = False
        else:
            raise

    extract_thumbnail(output_path, thumbnail_path, at_sec=min(1.5, final_duration / 3.0))

    return {
        "file_path": str(output_path),
        "thumbnail_path": str(thumbnail_path) if thumbnail_path.exists() else "",
        "duration": round(final_duration, 2),
        "width": tw,
        "height": th,
        "encoder": "h264_nvenc" if nvenc else "libx264",
        "silence_removed": applied_silence_removal,
        "subtitles_burned": bool(ass_path and ass_path.exists()),
        "facecam_box": facecam_box,
        "layout": f"gaming_{facecam_pos}_{cam_pct}",
    }
