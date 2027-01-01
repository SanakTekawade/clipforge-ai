from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import cv2
import numpy as np

logger = logging.getLogger(__name__)


def _detect_faces_mediapipe(frame_rgb: np.ndarray, detector: Any) -> list[tuple[float, float, float]]:
    """Return list of (cx_norm, cy_norm, area_norm) using MediaPipe if available."""
    res = detector.process(frame_rgb)
    out: list[tuple[float, float, float]] = []
    if not res or not getattr(res, "detections", None):
        return out
    for det in res.detections:
        bbox = det.location_data.relative_bounding_box
        cx = bbox.xmin + bbox.width / 2.0
        cy = bbox.ymin + bbox.height / 2.0
        area = max(0.0, bbox.width * bbox.height)
        if 0.0 <= cx <= 1.0 and 0.0 <= cy <= 1.0 and area > 0.002:
            out.append((cx, cy, area))
    return out


def _detect_faces_opencv(
    gray: np.ndarray,
    frontal: cv2.CascadeClassifier,
    profile: cv2.CascadeClassifier | None,
) -> list[tuple[float, float, float]]:
    h, w = gray.shape[:2]
    if w == 0 or h == 0:
        return []
    out: list[tuple[float, float, float]] = []
    faces = frontal.detectMultiScale(
        gray,
        scaleFactor=1.15,
        minNeighbors=5,
        minSize=(max(24, w // 18), max(24, h // 18)),
    )
    if len(faces) == 0 and profile is not None:
        faces = profile.detectMultiScale(
            gray,
            scaleFactor=1.15,
            minNeighbors=4,
            minSize=(max(24, w // 18), max(24, h // 18)),
        )
    for (fx, fy, fw, fh) in faces:
        cx = (fx + fw / 2.0) / w
        cy = (fy + fh / 2.0) / h
        area = (fw * fh) / float(w * h)
        if area > 0.002:
            out.append((float(cx), float(cy), float(area)))
    return out


def track_speaker_positions(
    video_path: Path,
    start_sec: float,
    end_sec: float,
    sample_fps: float = 2.5,
    max_samples: int = 90,
) -> list[tuple[float, float]]:
    """
    Analyze video frames between start_sec and end_sec and return smoothed
    normalized speaker center points [(rel_time_sec, cx_norm), ...].
    Falls back to [(0.0, 0.5)] if no faces are detected.
    """
    duration = max(0.5, end_sec - start_sec)
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return [(0.0, 0.5)]

    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    mp_detector = None
    frontal_cascade = None
    profile_cascade = None

    try:
        try:
            import mediapipe as mp

            if hasattr(mp, "solutions") and hasattr(mp.solutions, "face_detection"):
                mp_detector = mp.solutions.face_detection.FaceDetection(
                    model_selection=1, min_detection_confidence=0.55
                )
        except Exception:
            mp_detector = None

        if mp_detector is None:
            cascade_dir = cv2.data.haarcascades
            frontal_cascade = cv2.CascadeClassifier(cascade_dir + "haarcascade_frontalface_default.xml")
            p_path = cascade_dir + "haarcascade_profileface.xml"
            if Path(p_path).exists():
                profile_cascade = cv2.CascadeClassifier(p_path)

        num_samples = max(2, min(max_samples, int(round(duration * sample_fps))))
        step_sec = duration / max(1, num_samples - 1)

        raw_points: list[tuple[float, float]] = []
        last_cx = 0.5
        detected_count = 0

        for i in range(num_samples):
            rel_t = min(duration, i * step_sec)
            abs_t = start_sec + rel_t
            frame_idx = int(round(abs_t * fps))
            if total_frames > 0 and frame_idx >= total_frames:
                frame_idx = max(0, total_frames - 1)
            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
            ok, frame = cap.read()
            if not ok or frame is None:
                raw_points.append((rel_t, last_cx))
                continue

            # Downscale for speed
            h, w = frame.shape[:2]
            if w > 640:
                scale = 640.0 / w
                small = cv2.resize(frame, (640, int(round(h * scale))))
            else:
                small = frame

            faces: list[tuple[float, float, float]] = []
            if mp_detector is not None:
                rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
                faces = _detect_faces_mediapipe(rgb, mp_detector)
            elif frontal_cascade is not None:
                gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
                faces = _detect_faces_opencv(gray, frontal_cascade, profile_cascade)

            if faces:
                detected_count += 1
                # Score each face: prefer larger area + temporal continuity near last speaker
                def face_score(f: tuple[float, float, float]) -> float:
                    cx, _cy, area = f
                    dist_penalty = abs(cx - last_cx) * 0.65
                    center_bonus = (0.5 - abs(cx - 0.5)) * 0.15
                    return (area * 10.0) + center_bonus - dist_penalty

                best = max(faces, key=face_score)
                last_cx = float(best[0])
                raw_points.append((rel_t, last_cx))
            else:
                raw_points.append((rel_t, last_cx))

        if detected_count == 0 or not raw_points:
            return [(0.0, 0.5), (round(duration, 2), 0.5)]

        # Apply deadzone + exponential moving average smoothing so panning feels natural
        smoothed: list[tuple[float, float]] = []
        ema = raw_points[0][1]
        alpha = 0.28
        deadzone = 0.045
        for rel_t, cx in raw_points:
            if abs(cx - ema) > deadzone:
                ema = ema + alpha * (cx - ema)
            ema = max(0.08, min(0.92, ema))
            smoothed.append((round(rel_t, 2), round(ema, 4)))

        # Simplify to <= 16 evenly spaced control points for compact FFmpeg expressions
        if len(smoothed) > 16:
            idxs = np.linspace(0, len(smoothed) - 1, 16, dtype=int)
            smoothed = [smoothed[i] for i in idxs]

        return smoothed
    except Exception as exc:
        logger.warning("Face tracking fallback to center: %s", exc)
        return [(0.0, 0.5), (round(duration, 2), 0.5)]
    finally:
        cap.release()
        if mp_detector is not None:
            try:
                mp_detector.close()
            except Exception:
                pass


def build_ffmpeg_crop_x_expr(
    points: list[tuple[float, float]],
    src_w: int,
    crop_w: int,
    manual_offset_x: float = 0.5,
) -> str:
    """
    Build an FFmpeg piecewise-linear expression for `crop=w:h:x:y` so the crop window
    tracks the speaker smoothly without re-encoding frame-by-frame in Python.
    """
    max_x = max(0, src_w - crop_w)
    if max_x <= 0:
        return "0"

    shift = (manual_offset_x - 0.5) * max_x

    def cx_to_x(cx_norm: float) -> int:
        target = cx_norm * src_w - crop_w / 2.0 + shift
        return int(round(max(0.0, min(float(max_x), target))))

    if not points or len(points) == 1:
        cx = points[0][1] if points else 0.5
        return str(cx_to_x(cx))

    xs = [(t, cx_to_x(cx)) for t, cx in points]
    # If speaker barely moved across entire clip, use a clean constant
    x_vals = [x for _, x in xs]
    if max(x_vals) - min(x_vals) < 18:
        avg_x = int(round(sum(x_vals) / len(x_vals)))
        return str(avg_x)

    # Nested if(lt(t,t1), lerp(x0,x1), ...) expression
    expr = str(xs[-1][1])
    for i in range(len(xs) - 2, -1, -1):
        t0, x0 = xs[i]
        t1, x1 = xs[i + 1]
        dt = max(0.05, t1 - t0)
        if x0 == x1:
            seg_expr = str(x0)
        else:
            seg_expr = f"({x0}+({x1-x0})*(t-{t0:.2f})/{dt:.2f})"
        expr = f"if(lt(t,{t1:.2f}),{seg_expr},{expr})"

    return f"clip({expr},0,{max_x})"
