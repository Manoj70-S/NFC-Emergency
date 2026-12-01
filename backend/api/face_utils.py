"""
Face recognition compatibility bridge for HealthTag.

Delegates to `api.biometric_service` (OpenCV face detection + quality checks,
MediaPipe 3D active liveness, MiniFASNet PAD, and 512-dimensional ArcFace embeddings).
"""

from .biometric_service import (  # noqa: F401
    analyze_frame_quality_and_faces,
    decode_b64_to_bgr_rgb,
    extract_arcface_embedding_from_frame,
    process_enrollment_frames,
    verify_1to1_face,
    verify_live_frames_only,
)

FACE_MODEL = "ArcFace"
DETECTOR_BACKEND = "opencv"


def verify_liveness_and_antispoof(frames_b64: list, challenge: str = "blink", device_info: dict | None = None) -> tuple:
    """Delegate liveness + MiniFASNet PAD checks to biometric_service."""
    return verify_live_frames_only(frames_b64, challenge_type=challenge, device_info=device_info)


def extract_enrolled_centroid(frames_b64: list, challenge: str = "blink", device_info: dict | None = None) -> list:
    """Delegate ArcFace 512-d centroid extraction to biometric_service."""
    vec, _ = process_enrollment_frames(frames_b64, challenge_type=challenge, device_info=device_info)
    return vec


def verify_face(stored_embedding: list, frames_b64: list, challenge: str = "blink", device_info: dict | None = None) -> tuple:
    """Delegate 1:1 ArcFace + PAD verification to biometric_service."""
    return verify_1to1_face(stored_embedding, frames_b64, challenge_type=challenge, device_info=device_info)
