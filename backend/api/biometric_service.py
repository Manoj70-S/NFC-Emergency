"""
Biometric Verification, Quality Control, Liveness & Presentation Attack Detection (PAD) Service.

Architecture:
  - Face Detection & Quality Control : OpenCV (Haar + Laplacian blur + luminance/contrast + IoU multi-face filter)
  - Active & 3D Liveness             : MediaPipe FaceLandmarker (blendshapes blink, yaw, 3D nose-cheek parallax)
  - Passive & Neural PAD (ISO 30107-3 reference):
      1. DeepFace MiniFASNet ensemble (2.7_80x80_MiniFASNetV2 + 4_0_0_80x80_MiniFASNetV1SE)
      2. Texture/chrominance skin ratio, specular glare check, duplicate-frame/replay guard, temporal coherence
      3. Virtual camera device-label heuristic on submitted telemetry
  - Facial Recognition Embeddings    : ArcFace (ResNet100, 512-dimensional L2-normalized embeddings)
  - Privacy                          : Strictly in-memory processing; zero disk writes; no biometric data logged.

Known PAD Limitations (per security policy):
  - MiniFASNetV2/V1SE + active/passive heuristics defend effectively against printed photos, static screens,
    duplicate-frame injections, and naive video replays, but are NOT immune to high-end adversarial real-time
    deepfake video streams, hyper-realistic silicone 3D masks, or kernel-level virtual webcam spoofing.
"""

from __future__ import annotations

import base64
import hashlib
import io
import logging
import os
import sys
import threading
from dataclasses import dataclass
from typing import Any

import numpy as np
from django.conf import settings

logger = logging.getLogger("api")

MAX_DECODED_FRAME_BYTES = 2_500_000  # 2.5 MB per frame
VIRTUAL_CAMERA_KEYWORDS = (
    "obs virtual",
    "obs-camera",
    "manycam",
    "snap camera",
    "splitcam",
    "youcam",
    "xsplit",
    "vcam",
    "droidcam",
    "iriun",
    "epoccam",
    "camtwist",
)

_lock = threading.Lock()
_cascade_instance = None
_landmarker_instance = None
_fasnet_instance = None
_arcface_ready = False
_sface_recognizer = None
_yunet_detector = None
_warmup_started = False


def get_active_backend_mode() -> str:
    raw = str(getattr(settings, "FACE_RECOGNITION_BACKEND", "arcface")).strip().lower()
    return "sface" if raw == "sface" else "arcface"


def get_active_model_name() -> str:
    return "SFace" if get_active_backend_mode() == "sface" else "ArcFace"


def get_expected_embedding_dim() -> int:
    return 128 if get_active_backend_mode() == "sface" else 512


def _is_low_memory_mode() -> bool:
    return bool(getattr(settings, "IS_LOW_MEMORY_ENV", False)) or get_active_backend_mode() == "sface"


def trigger_background_warmup() -> None:
    """Pre-load active facial recognition and PAD models off the request path once per worker."""
    global _warmup_started
    if _warmup_started or "test" in sys.argv:
        return
    with _lock:
        if _warmup_started:
            return
        _warmup_started = True

    loaders = (
        (_get_haar_cascade, _get_yunet_detector, _get_sface_recognizer)
        if _is_low_memory_mode()
        else (_get_haar_cascade, _get_mediapipe_landmarker, _get_fasnet, _ensure_arcface)
    )

    def _warm():
        for fn in loaders:
            try:
                fn()
            except Exception:
                pass

    threading.Thread(target=_warm, daemon=True, name="biometric-warmup").start()


@dataclass
class FrameAnalysis:
    bgr: np.ndarray
    rgb: np.ndarray
    face_box: tuple[int, int, int, int]
    quality: dict[str, Any]
    frame_hash: str


def decode_b64_to_bgr_rgb(b64_frame: str) -> tuple[np.ndarray, np.ndarray, str]:
    """Decode base64 JPEG/PNG frame purely in memory. Returns (bgr, rgb, sha256_hex)."""
    import cv2
    from PIL import Image

    if not isinstance(b64_frame, str) or not b64_frame.strip():
        raise ValueError("Empty frame payload.")
    raw_str = b64_frame.strip()
    if "," in raw_str and raw_str.startswith("data:"):
        raw_str = raw_str.split(",", 1)[1]

    try:
        image_bytes = base64.b64decode(raw_str, validate=True)
    except Exception:
        # Fallback for unpadded base64 from canvas encoders
        try:
            image_bytes = base64.b64decode(raw_str)
        except Exception as exc:
            raise ValueError("Invalid base64 camera frame.") from exc

    if not image_bytes or len(image_bytes) > MAX_DECODED_FRAME_BYTES:
        raise ValueError("Frame size invalid or exceeds maximum allowed payload.")

    frame_hash = hashlib.sha256(image_bytes).hexdigest()
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    rgb = np.array(img, dtype=np.uint8)
    ih, iw = rgb.shape[:2]
    if iw < 160 or ih < 160:
        raise ValueError("Camera resolution too low (minimum 160x160 required).")

    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    return bgr, rgb, frame_hash


def _get_haar_cascade():
    global _cascade_instance
    if _cascade_instance is not None and not _cascade_instance.empty():
        return _cascade_instance

    import cv2

    deepface_home = os.environ.get("DEEPFACE_HOME", str(settings.BASE_DIR))
    candidates = [
        os.path.join(str(settings.BASE_DIR), ".deepface", "weights", "haarcascade_frontalface_default.xml"),
        os.path.join(deepface_home, ".deepface", "weights", "haarcascade_frontalface_default.xml"),
        os.path.join(os.path.dirname(cv2.__file__), "data", "haarcascade_frontalface_default.xml"),
    ]
    if hasattr(cv2, "data") and hasattr(cv2.data, "haarcascades"):
        candidates.append(os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml"))

    with _lock:
        if _cascade_instance is not None and not _cascade_instance.empty():
            return _cascade_instance
        for path in candidates:
            if path and os.path.isfile(path):
                clf = cv2.CascadeClassifier(path)
                if not clf.empty():
                    _cascade_instance = clf
                    return _cascade_instance
    return None


def _get_mediapipe_landmarker():
    global _landmarker_instance
    if _is_low_memory_mode() or not getattr(settings, "ENABLE_MEDIAPIPE", True):
        return None
    if _landmarker_instance is False:
        return None
    if _landmarker_instance is not None:
        return _landmarker_instance

    candidates = [
        os.path.join(str(settings.BASE_DIR), "face_landmarker.task"),
        os.path.join(os.getcwd(), "face_landmarker.task"),
        os.path.join(os.getcwd(), "backend", "face_landmarker.task"),
    ]
    task_path = next((p for p in candidates if p and os.path.isfile(p)), None)
    if not task_path:
        logger.warning("MediaPipe face_landmarker.task not found; active challenge falls back to optical checks.")
        _landmarker_instance = False
        return None

    with _lock:
        if _landmarker_instance is not None:
            return _landmarker_instance if _landmarker_instance is not False else None
        try:
            from mediapipe.tasks import python as mp_python
            from mediapipe.tasks.python import vision as mp_vision

            opts = mp_vision.FaceLandmarkerOptions(
                base_options=mp_python.BaseOptions(model_asset_path=task_path),
                output_face_blendshapes=True,
                output_facial_transformation_matrixes=True,
                num_faces=3,
            )
            _landmarker_instance = mp_vision.FaceLandmarker.create_from_options(opts)
            return _landmarker_instance
        except Exception as exc:
            logger.warning("MediaPipe FaceLandmarker unavailable: %s", exc)
            _landmarker_instance = False
            return None


def _get_fasnet():
    global _fasnet_instance
    if _fasnet_instance is not None:
        return _fasnet_instance
    with _lock:
        if _fasnet_instance is None:
            from deepface.modules import modeling
            _fasnet_instance = modeling.build_model(task="spoofing", model_name="Fasnet")
        return _fasnet_instance


def _ensure_arcface():
    global _arcface_ready
    if _arcface_ready:
        return
    with _lock:
        if not _arcface_ready:
            from deepface import DeepFace
            DeepFace.build_model("ArcFace")
            _arcface_ready = True


def _resolve_weight_file(filename: str) -> str | None:
    deepface_home = os.environ.get("DEEPFACE_HOME", str(settings.BASE_DIR))
    for folder in (
        os.path.join(str(settings.BASE_DIR), ".deepface", "weights"),
        os.path.join(deepface_home, ".deepface", "weights"),
        os.path.join(os.getcwd(), ".deepface", "weights"),
        os.path.join(os.getcwd(), "backend", ".deepface", "weights"),
    ):
        candidate = os.path.join(folder, filename)
        if os.path.isfile(candidate):
            return candidate
    return None


def _get_sface_recognizer():
    global _sface_recognizer
    if _sface_recognizer is not None:
        return _sface_recognizer
    import cv2

    model_path = _resolve_weight_file("face_recognition_sface_2021dec.onnx")
    if not model_path:
        raise ValueError("face_model_unavailable: SFace ONNX weights file missing.")
    with _lock:
        if _sface_recognizer is None:
            _sface_recognizer = cv2.FaceRecognizerSF.create(model_path, "")
        return _sface_recognizer


def _get_yunet_detector():
    global _yunet_detector
    if _yunet_detector is False:
        return None
    if _yunet_detector is not None:
        return _yunet_detector
    import cv2

    model_path = _resolve_weight_file("face_detection_yunet_2023mar.onnx")
    if not model_path:
        _yunet_detector = False
        return None
    with _lock:
        if _yunet_detector is None:
            try:
                _yunet_detector = cv2.FaceDetectorYN.create(model_path, "", (320, 320), 0.75, 0.3, 50)
            except Exception as exc:
                logger.warning("YuNet detector unavailable: %s", exc)
                _yunet_detector = False
                return None
        return _yunet_detector if _yunet_detector is not False else None


def _detect_yunet_faces(bgr: np.ndarray) -> tuple[list[tuple[int, int, int, int]], Any]:
    detector = _get_yunet_detector()
    if detector is None:
        return [], None
    ih, iw = bgr.shape[:2]
    with _lock:
        detector.setInputSize((iw, ih))
        _, raw_faces = detector.detect(bgr)
    if raw_faces is None or len(raw_faces) == 0:
        return [], None
    boxes = []
    for row in raw_faces:
        bx, by, bw, bh = [max(0, int(round(v))) for v in row[:4]]
        if bw > 0 and bh > 0:
            boxes.append((bx, by, min(iw - bx, bw), min(ih - by, bh)))
    return boxes, raw_faces


def _compute_lightweight_pad_score(fa: FrameAnalysis) -> float:
    """Estimate PAD confidence in <2 MB RAM using skin chrominance, glare, and Laplacian texture."""
    skin_term = min(1.0, float(fa.quality.get("skin_ratio", 0.0)) / 0.28)
    glare_term = max(0.0, 1.0 - float(fa.quality.get("specular_ratio", 0.0)) / 0.35)
    sharp_term = min(1.0, float(fa.quality.get("blur_variance", 0.0)) / 70.0)
    return round(0.45 * skin_term + 0.30 * glare_term + 0.25 * sharp_term, 4)


def _merge_overlapping_boxes(boxes: list[tuple[int, int, int, int]], iou_thresh: float = 0.30) -> list[tuple[int, int, int, int]]:
    """Collapse duplicate overlapping detections while preserving distinct faces."""
    if len(boxes) <= 1:
        return boxes

    ordered = sorted(boxes, key=lambda b: b[2] * b[3], reverse=True)
    kept: list[tuple[int, int, int, int]] = []
    for box in ordered:
        x1, y1, w1, h1 = box
        duplicate = False
        for kx, ky, kw, kh in kept:
            ix1 = max(x1, kx)
            iy1 = max(y1, ky)
            ix2 = min(x1 + w1, kx + kw)
            iy2 = min(y1 + h1, ky + kh)
            iw = max(0, ix2 - ix1)
            ih = max(0, iy2 - iy1)
            inter = iw * ih
            union = w1 * h1 + kw * kh - inter
            if union > 0 and (inter / union) >= iou_thresh:
                duplicate = True
                break
        if not duplicate:
            kept.append(box)
    return kept


def inspect_device_telemetry(device_info: dict | None) -> tuple[bool, str]:
    """Detect obvious user-space virtual webcam injectors from camera metadata."""
    if not isinstance(device_info, dict):
        return True, ""
    labels = []
    for key in ("camera_label", "device_label", "video_label"):
        if device_info.get(key):
            labels.append(str(device_info[key]).lower())
    for item in device_info.get("camera_labels") or []:
        labels.append(str(item).lower())

    for label in labels:
        for bad in VIRTUAL_CAMERA_KEYWORDS:
            if bad in label:
                return False, "virtual_camera_suspected"
    return True, ""


def analyze_frame_quality_and_faces(bgr: np.ndarray, rgb: np.ndarray, frame_hash: str) -> FrameAnalysis:
    """
    Detect faces with OpenCV, reject missing/multiple/clipped faces, and verify
    sharpness (Laplacian variance), brightness, and contrast.
    """
    import cv2

    ih, iw = bgr.shape[:2]
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)

    cascade = _get_haar_cascade()
    if cascade is None:
        raise ValueError("face_detector_unavailable: OpenCV Haar cascade is not loaded.")

    min_face_dim = max(44, int(min(ih, iw) * 0.14))
    raw_faces = cascade.detectMultiScale(
        gray,
        scaleFactor=1.1,
        minNeighbors=4,
        minSize=(min_face_dim, min_face_dim),
    )
    boxes = _merge_overlapping_boxes([tuple(map(int, b)) for b in raw_faces])

    # Cross-check with slightly looser threshold ONLY if primary found 0 faces
    if not boxes:
        loose_faces = cascade.detectMultiScale(
            gray,
            scaleFactor=1.08,
            minNeighbors=3,
            minSize=(min_face_dim, min_face_dim),
        )
        boxes = _merge_overlapping_boxes([tuple(map(int, b)) for b in loose_faces])

    # Fallback to YuNet / MediaPipe neural face detector when Haar misses rotated/glasses faces
    if not boxes:
        y_boxes, _ = _detect_yunet_faces(bgr)
        if y_boxes:
            boxes = sorted(
                [b for b in y_boxes if b[2] >= min_face_dim and b[3] >= min_face_dim],
                key=lambda b: b[2] * b[3],
                reverse=True,
            )

    if not boxes:
        landmarker = _get_mediapipe_landmarker()
        if landmarker is not None:
            import mediapipe as mp

            mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            mp_res = landmarker.detect(mp_img)
            if mp_res.face_landmarks:
                mp_boxes = []
                for fl in mp_res.face_landmarks:
                    xs = [p.x * iw for p in fl]
                    ys = [p.y * ih for p in fl]
                    bx1 = max(0, int(min(xs)))
                    by1 = max(0, int(min(ys)))
                    bw = min(iw - bx1, max(1, int(max(xs) - bx1)))
                    bh = min(ih - by1, max(1, int(max(ys) - by1)))
                    if bw >= min_face_dim and bh >= min_face_dim:
                        mp_boxes.append((bx1, by1, bw, bh))
                boxes = sorted(mp_boxes, key=lambda b: b[2] * b[3], reverse=True)

    if len(boxes) == 0:
        raise ValueError("no_face_detected: No clear single face detected in the camera frame.")

    # Filter tiny spurious background boxes (< 32% area of primary face) before multi-face check
    primary_area = boxes[0][2] * boxes[0][3]
    significant_faces = [b for b in boxes if (b[2] * b[3]) >= primary_area * 0.32]
    if len(significant_faces) > 1:
        # Cross-check with MediaPipe or YuNet when available to avoid Haar background false positives
        landmarker = _get_mediapipe_landmarker()
        if landmarker is not None:
            import mediapipe as mp
            mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            mp_res = landmarker.detect(mp_img)
            if mp_res.face_landmarks and len(mp_res.face_landmarks) == 1:
                # Pick the Haar box closest to MediaPipe's detected face center
                pts = mp_res.face_landmarks[0]
                mp_cx = float(np.mean([p.x for p in pts])) * iw
                mp_cy = float(np.mean([p.y for p in pts])) * ih
                significant_faces = [
                    min(
                        significant_faces,
                        key=lambda b: ((b[0] + b[2] / 2.0) - mp_cx) ** 2 + ((b[1] + b[3] / 2.0) - mp_cy) ** 2,
                    )
                ]
            else:
                raise ValueError("multiple_faces_detected: Multiple faces detected in frame. Only one doctor may be in view.")
        else:
            y_boxes, _ = _detect_yunet_faces(bgr)
            sig_y = [b for b in y_boxes if (b[2] * b[3]) >= primary_area * 0.32]
            if len(sig_y) == 1:
                significant_faces = sig_y
            else:
                raise ValueError("multiple_faces_detected: Multiple faces detected in frame. Only one doctor may be in view.")

    x, y, w, h = significant_faces[0]
    if w < 44 or h < 44:
        raise ValueError("incomplete_face: Face appears too small or distant. Move closer to the camera.")

    # Check border truncation (incomplete facial capture)
    edge_margin = 2
    clipped_sides = sum([
        1 if x <= edge_margin and w < iw * 0.85 else 0,
        1 if y <= edge_margin and h < ih * 0.85 else 0,
        1 if (x + w) >= (iw - edge_margin) and w < iw * 0.85 else 0,
        1 if (y + h) >= (ih - edge_margin) and h < ih * 0.85 else 0,
    ])
    if clipped_sides >= 2:
        raise ValueError("incomplete_face: Face is clipped at frame edges. Center your full face inside the guide.")

    face_gray = gray[max(0, y):min(ih, y + h), max(0, x):min(iw, x + w)]
    face_bgr = bgr[max(0, y):min(ih, y + h), max(0, x):min(iw, x + w)]
    if face_gray.size == 0:
        raise ValueError("incomplete_face: Invalid face region.")

    # Quality metrics
    blur_var = float(cv2.Laplacian(face_gray, cv2.CV_64F).var())
    brightness = float(np.mean(face_gray))
    contrast = float(np.std(face_gray))

    min_blur = getattr(settings, "FACE_MIN_BLUR_VARIANCE", 35.0)
    min_bright = getattr(settings, "FACE_MIN_BRIGHTNESS", 35.0)
    max_bright = getattr(settings, "FACE_MAX_BRIGHTNESS", 235.0)

    if brightness < min_bright:
        raise ValueError("poor_lighting: Lighting is too dark. Improve ambient lighting before verification.")
    if brightness > max_bright:
        raise ValueError("poor_lighting: Lighting is overexposed. Reduce direct backlight or glare.")
    if blur_var < min_blur:
        raise ValueError("blurry_image: Camera frame is too blurry. Clean lens and hold steady.")
    if contrast < 16.0:
        raise ValueError("low_contrast: Facial contrast is insufficient for reliable verification.")

    # Chrominance skin-tone distribution & specular glare metrics for passive PAD
    ycrcb = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2YCrCb)
    cr = ycrcb[:, :, 1]
    cb = ycrcb[:, :, 2]
    skin_mask = (cr >= 130) & (cr <= 178) & (cb >= 74) & (cb <= 132)
    skin_ratio = float(np.mean(skin_mask))

    hsv = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2HSV)
    specular_ratio = float(np.mean((hsv[:, :, 2] > 245) & (hsv[:, :, 1] < 30)))

    return FrameAnalysis(
        bgr=bgr,
        rgb=rgb,
        face_box=(x, y, w, h),
        quality={
            "blur_variance": round(blur_var, 2),
            "brightness": round(brightness, 2),
            "contrast": round(contrast, 2),
            "skin_ratio": round(skin_ratio, 3),
            "specular_ratio": round(specular_ratio, 3),
        },
        frame_hash=frame_hash,
    )


def evaluate_pad_and_liveness(
    analyses: list[FrameAnalysis],
    *,
    challenge_type: str = "blink",
    require_multi_angle: bool = False,
) -> tuple[bool, str, dict[str, Any]]:
    """
    Execute multi-layered Presentation Attack Detection (PAD) + Active Challenge:
      1. Replay / duplicate-frame detection across byte hashes and pixel diffs
      2. Temporal optical motion check (blocks static photos)
      3. Specular reflection & skin chrominance sanity check (passive cues)
      4. MiniFASNet deep anti-spoofing ensemble on representative frames
      5. MediaPipe active challenge verification + 3D parallax + multi-face cross-check
    """
    from PIL import Image

    if len(analyses) < 2:
        return False, "insufficient_frames: At least 2 valid face frames are required.", {"liveness_status": "failed"}

    # 1. Exact duplicate byte-hash / static replay protection
    hashes = [a.frame_hash for a in analyses]
    if len(set(hashes)) < len(hashes):
        return (
            False,
            "spoof_suspected: Duplicate or replayed frames detected.",
            {"liveness_status": "spoof_suspected", "pad_score": 0.0},
        )

    # 2. Temporal frame difference check (rejects completely static images)
    grays = [np.array(Image.fromarray(a.rgb).convert("L").resize((64, 64)), dtype=np.float32) for a in analyses]
    diffs = [float(np.mean(np.abs(grays[i + 1] - grays[i]))) for i in range(len(grays) - 1)]
    mean_motion = float(np.mean(diffs)) if diffs else 0.0
    max_motion = float(max(diffs)) if diffs else 0.0
    motion_thresh = getattr(settings, "FACE_LIVENESS_PIXEL_DIFF_THRESHOLD", 0.4)
    if max_motion < 0.15 or mean_motion < motion_thresh:
        return (
            False,
            "spoof_suspected: Static image or frozen video stream detected. Move slightly or blink naturally.",
            {"liveness_status": "spoof_suspected", "pad_score": 0.0, "mean_motion": round(mean_motion, 3)},
        )

    # 3. Passive glare & natural skin chrominance check
    avg_specular = float(np.mean([a.quality["specular_ratio"] for a in analyses]))
    avg_skin = float(np.mean([a.quality["skin_ratio"] for a in analyses]))
    if avg_specular > 0.42:
        return (
            False,
            "spoof_suspected: Excessive screen/glass reflection detected across facial surface.",
            {"liveness_status": "spoof_suspected", "pad_score": 0.0},
        )
    if avg_skin < 0.12:
        return (
            False,
            "spoof_suspected: Natural facial skin chromatic characteristics missing (possible monochrome print or mask).",
            {"liveness_status": "spoof_suspected", "pad_score": 0.0},
        )

    # 4. Presentation Attack Detection (MiniFASNet neural PAD or low-memory optical PAD)
    pad_min = getattr(settings, "FACE_PAD_MIN_SCORE", 0.55)
    sample_indices = sorted({0, len(analyses) - 1})
    if _is_low_memory_mode():
        # shortcut: TensorFlow+MiniFASNet (~353+ MB) OOMs 512 MB Free containers; upgrade via BIOMETRIC_LOW_MEMORY=False on >=2 GB RAM
        pad_scores = [_compute_lightweight_pad_score(analyses[idx]) for idx in sample_indices]
        mean_pad_score = float(np.mean(pad_scores))
        if mean_pad_score < pad_min:
            return (
                False,
                "spoof_suspected: Low natural facial micro-texture or screen reflection detected.",
                {"liveness_status": "spoof_suspected", "pad_score": round(mean_pad_score, 4)},
            )
    else:
        fasnet = _get_fasnet()
        pad_scores = []
        pad_flags = []
        for idx in sample_indices:
            fa = analyses[idx]
            is_real, score = fasnet.analyze(img=fa.bgr, facial_area=fa.face_box)
            pad_flags.append(bool(is_real))
            pad_scores.append(float(score))

        mean_pad_score = float(np.mean(pad_scores))
        min_pad_votes = max(1, len(pad_flags) - 1) if len(pad_flags) >= 3 else len(pad_flags)
        if sum(pad_flags) < min_pad_votes or mean_pad_score < pad_min:
            return (
                False,
                "spoof_suspected: Presentation attack detected by anti-spoofing model (print, screen, or mask suspected).",
                {"liveness_status": "spoof_suspected", "pad_score": round(mean_pad_score, 4)},
            )

    # 5. MediaPipe Active Challenge + Multi-Face Cross-Check + 3D Parallax
    landmarker = _get_mediapipe_landmarker()
    blink_scores: list[float] = []
    ear_values: list[float] = []
    yaw_angles: list[float] = []
    nose_ratios: list[float] = []

    if landmarker is not None:
        import mediapipe as mp

        for fa in analyses:
            mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=fa.rgb)
            res = landmarker.detect(mp_img)
            if not res.face_landmarks:
                continue
            if len(res.face_landmarks) > 1:
                # Ignore tiny distant background faces (< 32% area of primary face)
                areas = []
                for fl in res.face_landmarks:
                    xs = [p.x for p in fl]
                    ys = [p.y for p in fl]
                    areas.append((max(xs) - min(xs)) * (max(ys) - min(ys)))
                max_area = max(areas) if areas else 0.0
                sig_count = sum(1 for a in areas if a >= max_area * 0.32)
                if sig_count > 1:
                    return (
                        False,
                        "multiple_faces_detected: Multiple faces detected during liveness verification.",
                        {"liveness_status": "failed", "pad_score": round(mean_pad_score, 4)},
                    )
                primary_idx = int(np.argmax(areas))
                pts = res.face_landmarks[primary_idx]
                blend_idx = primary_idx
            else:
                pts = res.face_landmarks[0]
                blend_idx = 0

            if res.face_blendshapes and blend_idx < len(res.face_blendshapes):
                shapes = {b.category_name: b.score for b in res.face_blendshapes[blend_idx]}
                blink_scores.append((shapes.get("eyeBlinkLeft", 0.0) + shapes.get("eyeBlinkRight", 0.0)) / 2.0)

            eye_h = abs(pts[159].y - pts[145].y)
            eye_w = abs(pts[133].x - pts[33].x)
            if eye_w > 1e-4:
                ear_values.append(eye_h / eye_w)

            if res.facial_transformation_matrixes and blend_idx < len(res.facial_transformation_matrixes):
                mat = res.facial_transformation_matrixes[blend_idx]
                yaw = float(np.degrees(np.arctan2(mat[0, 2], mat[2, 2])))
                yaw_angles.append(yaw)

            # 3D nose-tip parallax relative to left/right cheekbones (harder for flat 2D print rotation)
            face_span = abs(pts[454].x - pts[234].x)
            if face_span > 1e-4:
                nose_ratios.append((pts[1].x - pts[234].x) / face_span)

        if len(ear_values) < 2 and len(yaw_angles) < 2:
            return (
                False,
                "liveness_failed: Live facial landmarks could not be tracked across frames.",
                {"liveness_status": "failed", "pad_score": round(mean_pad_score, 4)},
            )

        blink_delta = (max(blink_scores) - min(blink_scores)) if len(blink_scores) >= 2 else 0.0
        ear_delta = (max(ear_values) - min(ear_values)) if len(ear_values) >= 2 else 0.0
        yaw_delta = (max(yaw_angles) - min(yaw_angles)) if len(yaw_angles) >= 2 else 0.0
        nose_parallax = (max(nose_ratios) - min(nose_ratios)) if len(nose_ratios) >= 2 else 0.0

        ch = (challenge_type or "blink").lower()
        has_blink = blink_delta >= 0.06 or ear_delta >= 0.022
        has_3d_motion = yaw_delta >= 1.5 or nose_parallax >= 0.010

        if ch == "blink":
            if not has_blink:
                return (
                    False,
                    "liveness_failed: Natural eye blink challenge was not detected. Blink once clearly during capture.",
                    {"liveness_status": "failed", "pad_score": round(mean_pad_score, 4)},
                )
        elif ch in ("turn_left", "turn_right", "turn_head"):
            if yaw_delta < 2.0 and nose_parallax < 0.010 and not has_blink:
                return (
                    False,
                    "liveness_failed: Required head turn was not detected. Turn your head slightly to the side and back.",
                    {"liveness_status": "failed", "pad_score": round(mean_pad_score, 4)},
                )

        if require_multi_angle and not has_blink:
            return (
                False,
                "incomplete_enrollment: Natural eye blink is required during capture.",
                {"liveness_status": "failed", "pad_score": round(mean_pad_score, 4)},
            )

    return True, "Liveness and PAD verification passed.", {
        "liveness_status": "passed",
        "pad_score": round(mean_pad_score, 4),
    }


def extract_arcface_embedding_from_frame(fa: FrameAnalysis) -> np.ndarray:
    """Extract a 512-dimensional L2-normalized ArcFace embedding from an analyzed frame."""
    from deepface import DeepFace

    _ensure_arcface()
    ih, iw = fa.bgr.shape[:2]
    x, y, w, h = fa.face_box
    pad_x = int(w * 0.28)
    pad_y = int(h * 0.28)
    x1, y1 = max(0, x - pad_x), max(0, y - pad_y)
    x2, y2 = min(iw, x + w + pad_x), min(ih, y + h + pad_y)
    roi = fa.bgr[y1:y2, x1:x2] if (x2 > x1 and y2 > y1) else fa.bgr

    reps = DeepFace.represent(
        img_path=roi,
        model_name="ArcFace",
        detector_backend="opencv",
        enforce_detection=False,
        align=True,
    )
    if not reps or "embedding" not in reps[0]:
        raise ValueError("Failed to compute ArcFace embedding.")

    if len(reps) > 1:
        # Guard if alignment detector sees an extra face missed earlier
        ih, iw = fa.bgr.shape[:2]
        sig = [r for r in reps if r.get("face_confidence", 1.0) > 0.5 and (r.get("facial_area", {}).get("w", 0) * r.get("facial_area", {}).get("h", 0)) >= 0.03 * ih * iw]
        if len(sig) > 1:
            raise ValueError("multiple_faces_detected: Multiple faces detected during embedding alignment.")

    vec = np.array(reps[0]["embedding"], dtype=np.float64)
    if vec.shape[0] != 512:
        raise ValueError(f"Expected 512-d ArcFace embedding, got {vec.shape[0]}-d.")
    norm = np.linalg.norm(vec)
    if norm <= 0:
        raise ValueError("Zero-norm facial embedding rejected.")
    return vec / norm


def extract_sface_embedding_from_frame(fa: FrameAnalysis) -> np.ndarray:
    """Extract a 128-dimensional L2-normalized OpenCV SFace embedding in <80 MB RAM."""
    import cv2

    recognizer = _get_sface_recognizer()
    _, yunet_raw = _detect_yunet_faces(fa.bgr)
    if yunet_raw is not None and len(yunet_raw) > 0:
        if len(yunet_raw) > 1:
            ih, iw = fa.bgr.shape[:2]
            sig_y = [r for r in yunet_raw if float(r[2] * r[3]) >= 0.03 * ih * iw and float(r[14]) >= 0.60]
            if len(sig_y) > 1:
                raise ValueError("multiple_faces_detected: Multiple faces detected during embedding alignment.")
        best_row = max(yunet_raw, key=lambda r: float(r[2] * r[3]))
        aligned = recognizer.alignCrop(fa.bgr, best_row)
    else:
        ih, iw = fa.bgr.shape[:2]
        x, y, w, h = fa.face_box
        pad_x, pad_y = int(w * 0.2), int(h * 0.2)
        x1, y1 = max(0, x - pad_x), max(0, y - pad_y)
        x2, y2 = min(iw, x + w + pad_x), min(ih, y + h + pad_y)
        roi = fa.bgr[y1:y2, x1:x2] if (x2 > x1 and y2 > y1) else fa.bgr
        aligned = cv2.resize(roi, (112, 112), interpolation=cv2.INTER_AREA)

    with _lock:
        feat = recognizer.feature(aligned)
    vec = np.array(feat, dtype=np.float64).reshape(-1)
    if vec.shape[0] != 128:
        raise ValueError(f"Expected 128-d SFace embedding, got {vec.shape[0]}-d.")
    norm = np.linalg.norm(vec)
    if norm <= 0:
        raise ValueError("Zero-norm facial embedding rejected.")
    return vec / norm


def _extract_active_embedding(fa: FrameAnalysis) -> np.ndarray:
    if get_active_backend_mode() == "sface":
        return extract_sface_embedding_from_frame(fa)
    return extract_arcface_embedding_from_frame(fa)


def process_enrollment_frames(
    frames_b64: list[str],
    *,
    challenge_type: str = "blink",
    device_info: dict | None = None,
) -> tuple[list[float], dict[str, Any]]:
    """
    Validate quality, multi-face, PAD, active liveness, and extract an L2-normalized
    512-dimensional ArcFace centroid vector from 3+ diverse webcam samples.
    """
    cam_ok, cam_err = inspect_device_telemetry(device_info)
    if not cam_ok:
        raise ValueError(f"{cam_err}: Virtual camera injection is not permitted for biometric enrollment.")

    if not frames_b64 or len(frames_b64) < 3:
        raise ValueError("insufficient_frames: At least 3 distinct facial samples are required for enrollment.")

    analyses: list[FrameAnalysis] = []
    for raw in frames_b64:
        bgr, rgb, hsh = decode_b64_to_bgr_rgb(raw)
        fa = analyze_frame_quality_and_faces(bgr, rgb, hsh)
        analyses.append(fa)

    passed, msg, metrics = evaluate_pad_and_liveness(
        analyses,
        challenge_type=challenge_type,
        require_multi_angle=True,
    )
    if not passed:
        raise ValueError(msg)

    # Sample up to 3 evenly-spaced frames for face centroid to keep enrollment fast
    step = max(1, len(analyses) // 3)
    sampled = analyses[::step][:3]
    vectors = [_extract_active_embedding(fa) for fa in sampled]
    # Ensure all enrollment captures belong to the same doctor face
    anchor = vectors[0]
    for v in vectors[1:]:
        if float(np.dot(anchor, v)) < 0.30:
            raise ValueError("inconsistent_frames: Enrollment frames do not consistently depict the same face.")

    centroid = np.mean(vectors, axis=0)
    norm = np.linalg.norm(centroid)
    if norm <= 0:
        raise ValueError("Invalid centroid embedding.")
    centroid = centroid / norm
    return centroid.tolist(), metrics


def verify_live_frames_only(
    frames_b64: list[str],
    *,
    challenge_type: str = "blink",
    device_info: dict | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    """Run quality + multi-face + PAD + active liveness check without matching."""
    cam_ok, cam_err = inspect_device_telemetry(device_info)
    if not cam_ok:
        return False, f"{cam_err}: Virtual camera usage rejected.", {"liveness_status": "spoof_suspected"}

    analyses: list[FrameAnalysis] = []
    for raw in frames_b64:
        try:
            bgr, rgb, hsh = decode_b64_to_bgr_rgb(raw)
            fa = analyze_frame_quality_and_faces(bgr, rgb, hsh)
            analyses.append(fa)
        except ValueError as exc:
            return False, str(exc), {"liveness_status": "failed"}

    return evaluate_pad_and_liveness(analyses, challenge_type=challenge_type)


def verify_1to1_face(
    stored_embedding: list[float],
    frames_b64: list[str],
    *,
    challenge_type: str = "blink",
    device_info: dict | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    """
    1:1 face verification strictly against the claimed doctor's registered 512-d ArcFace template.
    Never exposes embeddings or numeric similarity scores in external APIs.
    """
    expected_dim = get_expected_embedding_dim()
    if len(stored_embedding) != expected_dim:
        return (
            False,
            f"template_upgrade_required: Enrolled template format is incompatible with {get_active_model_name()} {expected_dim}-d; authorized re-enrollment required.",
            {"liveness_status": "not_checked", "verification_status": "failed"},
        )

    cam_ok, cam_err = inspect_device_telemetry(device_info)
    if not cam_ok:
        return (
            False,
            f"{cam_err}: Virtual camera injection rejected.",
            {"liveness_status": "spoof_suspected", "verification_status": "spoof_suspected"},
        )

    if not frames_b64 or len(frames_b64) < 3:
        return (
            False,
            "insufficient_frames: Minimum 3 live frames required for biometric verification.",
            {"liveness_status": "failed", "verification_status": "failed"},
        )

    analyses: list[FrameAnalysis] = []
    for raw in frames_b64:
        try:
            bgr, rgb, hsh = decode_b64_to_bgr_rgb(raw)
            fa = analyze_frame_quality_and_faces(bgr, rgb, hsh)
            analyses.append(fa)
        except ValueError as exc:
            return (
                False,
                str(exc),
                {"liveness_status": "failed", "verification_status": "failed"},
            )

    liveness_ok, live_msg, live_metrics = evaluate_pad_and_liveness(
        analyses,
        challenge_type=challenge_type,
        require_multi_angle=False,
    )
    if not liveness_ok:
        return False, live_msg, {
            **live_metrics,
            "verification_status": live_metrics.get("liveness_status", "failed"),
        }

    stored_vec = np.array(stored_embedding, dtype=np.float64)
    norm = np.linalg.norm(stored_vec)
    if norm <= 0:
        return False, "invalid_template: Corrupted biometric template.", {
            **live_metrics,
            "verification_status": "failed",
        }
    stored_vec = stored_vec / norm

    step = max(1, len(analyses) // 3)
    sampled = analyses[::step][:3]
    sim_threshold = getattr(settings, "FACE_ARC_SIMILARITY_THRESHOLD", 0.38)
    similarities = []
    # Check 2 spaced frames first; skip the 3rd pass unless tie-breaker is needed
    for fa in sampled[:2]:
        try:
            cand = _extract_active_embedding(fa)
            similarities.append(float(np.dot(stored_vec, cand)))
        except ValueError as exc:
            return False, str(exc), {**live_metrics, "verification_status": "failed"}

    passing_first_two = sum(1 for s in similarities if s >= sim_threshold)
    if len(sampled) >= 3 and passing_first_two == 1:
        try:
            cand = _extract_active_embedding(sampled[2])
            similarities.append(float(np.dot(stored_vec, cand)))
        except ValueError as exc:
            return False, str(exc), {**live_metrics, "verification_status": "failed"}

    median_sim = float(np.median(similarities))
    best_sim = float(max(similarities))
    passing_frames = sum(1 for s in similarities if s >= sim_threshold)

    # Require majority consistency AND strong median similarity so uncertain/borderline captures fail closed
    passed = median_sim >= sim_threshold and passing_frames >= min(2, len(similarities)) and best_sim >= sim_threshold
    if not passed:
        logger.info("Doctor 1:1 ArcFace verification rejected (failed similarity policy).")
        return False, "face_mismatch: Live face does not match enrolled doctor biometric template.", {
            **live_metrics,
            "verification_status": "failed",
        }

    return True, "Face and liveness verification succeeded.", {
        **live_metrics,
        "verification_status": "passed",
    }
