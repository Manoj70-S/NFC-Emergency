"""
Siamese Neural Network for Face Verification.
Based on Nicholas Renotte's FaceRecognition architecture (Koch et al., 2015).

Architecture:
1. Twin inputs: Anchor image & Candidate image (both 100x100x3 normalized).
2. Shared CNN Feature Extractor (make_embedding):
   - Conv2D(64, 10x10) -> MaxPool(2x2)
   - Conv2D(128, 7x7)  -> MaxPool(2x2)
   - Conv2D(128, 4x4)  -> MaxPool(2x2)
   - Conv2D(256, 4x4)  -> Flatten()
   - Dense(4096, sigmoid) -> 4096-dimensional facial embedding vector.
3. Custom L1Dist layer: computes element-wise |u1 - u2| Manhattan distance.
4. Classification head: Dense(1, sigmoid) producing similarity score in [0.0, 1.0].
"""

import logging
import os
import cv2
import numpy as np

logger = logging.getLogger('api')

MODEL_PATH = os.path.join(os.path.dirname(__file__), 'siamesemodel.h5')

# Lazy TensorFlow / Keras layer definition for legacy compatibility
_L1DistClass = None

def _get_l1_dist_class():
    global _L1DistClass
    if _L1DistClass is not None:
        return _L1DistClass
    try:
        import tensorflow as tf
        from tensorflow.keras.layers import Layer

        class L1Dist(Layer):
            def __init__(self, **kwargs):
                super().__init__(**kwargs)

            def call(self, inputs, **kwargs):
                a = inputs[0]
                b = inputs[1]
                while isinstance(a, list):
                    a = a[0]
                while isinstance(b, list):
                    b = b[0]
                return tf.math.abs(a - b)

            def get_config(self):
                return super().get_config()

        _L1DistClass = L1Dist
        return _L1DistClass
    except Exception as e:
        logger.warning("Could not initialize L1Dist Keras layer: %s", e)
        return object


# ── Architecture Definitions ─────────────────────────────────────────────────

def make_embedding():
    """
    Constructs the shared feature extractor CNN.
    Input: (100, 100, 3) normalized RGB image.
    Output: 4096-dimensional facial embedding vector.
    """
    from tensorflow.keras.layers import Conv2D, Dense, Flatten, Input, MaxPooling2D
    from tensorflow.keras.models import Model

    inp = Input(shape=(100, 100, 3), name='input_image')

    # Block 1
    x = Conv2D(64, (10, 10), activation='relu', padding='valid')(inp)
    x = MaxPooling2D(pool_size=(2, 2), padding='same', strides=2)(x)

    # Block 2
    x = Conv2D(128, (7, 7), activation='relu', padding='valid')(x)
    x = MaxPooling2D(pool_size=(2, 2), padding='same', strides=2)(x)

    # Block 3
    x = Conv2D(128, (4, 4), activation='relu', padding='valid')(x)
    x = MaxPooling2D(pool_size=(2, 2), padding='same', strides=2)(x)

    # Block 4
    x = Conv2D(256, (4, 4), activation='relu', padding='valid')(x)
    x = Flatten()(x)
    x = Dense(4096, activation='sigmoid', name='embedding_vector')(x)

    return Model(inputs=[inp], outputs=[x], name='embedding')


def make_siamese_model(embedding_model=None):
    """
    Constructs the complete Siamese Neural Network combining two inputs
    through the shared embedding network and custom L1Dist layer.
    """
    from tensorflow.keras.layers import Dense, Input
    from tensorflow.keras.models import Model

    L1Dist = _get_l1_dist_class()

    input_image = Input(name='input_img', shape=(100, 100, 3))
    validation_image = Input(name='validation_img', shape=(100, 100, 3))

    if embedding_model is None:
        embedding_model = make_embedding()

    anchor_embedding = embedding_model(input_image)
    validation_embedding = embedding_model(validation_image)

    siamese_layer = L1Dist(name='distance')
    distances = siamese_layer([anchor_embedding, validation_embedding])

    classifier = Dense(1, activation='sigmoid', name='classification')(distances)

    return Model(
        inputs=[input_image, validation_image],
        outputs=classifier,
        name='SiameseModel',
    )


# ── Image Preprocessing & Face Cropping ──────────────────────────────────────

def _b64_to_rgb(b64_str: str) -> np.ndarray:
    """Decode a base64 JPEG/PNG string into an RGB uint8 numpy array."""
    import base64
    import io
    from PIL import Image
    image_bytes = base64.b64decode(b64_str)
    img = Image.open(io.BytesIO(image_bytes)).convert('RGB')
    return np.array(img)


def detect_and_crop_face(img_rgb: np.ndarray) -> np.ndarray | None:
    """
    Detect the face bounding box in an image, crop with safety margin,
    and return the cropped face image array (or None if no face found).
    Uses local OpenCV Haar cascade directly without downloading external models.
    """
    from .face_utils import _detect_and_crop
    crop, detected = _detect_and_crop(img_rgb)
    if crop is not None and crop.size > 0:
        return crop
    return None


def preprocess_face(face_rgb: np.ndarray) -> np.ndarray:
    """
    Preprocess a cropped face for the Siamese network.
    1. Resize to (100, 100) using bilinear interpolation.
    2. Normalize pixel values from [0, 255] to [0.0, 1.0].
    Returns shape (1, 100, 100, 3) float32 array.
    """
    resized = cv2.resize(face_rgb, (100, 100), interpolation=cv2.INTER_AREA)
    norm = resized.astype(np.float32) / 255.0
    return np.expand_dims(norm, axis=0)


def extract_siamese_input(b64_frame: str) -> np.ndarray | None:
    """
    Decode base64 frame, detect/crop face, and return (1, 100, 100, 3) tensor.
    """
    img_rgb = _b64_to_rgb(b64_frame)
    crop = detect_and_crop_face(img_rgb)
    if crop is None:
        return None
    return preprocess_face(crop)


# ── Model Singleton / Loader ─────────────────────────────────────────────────

_siamese_instance = None
_embedding_instance = None


def get_siamese_model():
    """
    Return cached (siamese_model, embedding_model) instances.
    Loads from disk if siamesemodel.h5 exists, otherwise creates and initializes them.
    """
    global _siamese_instance, _embedding_instance
    if _siamese_instance is not None and _embedding_instance is not None:
        return _siamese_instance, _embedding_instance

    import tensorflow as tf
    L1Dist = _get_l1_dist_class()

    if os.path.exists(MODEL_PATH):
        try:
            logger.info('Loading existing Siamese weights from %s', MODEL_PATH)
            _siamese_instance = tf.keras.models.load_model(
                MODEL_PATH,
                custom_objects={'L1Dist': L1Dist},
            )
            # Find the shared embedding layer
            for layer in _siamese_instance.layers:
                if layer.name == 'embedding':
                    _embedding_instance = layer
                    break
            if _embedding_instance is None:
                _embedding_instance = make_embedding()
            return _siamese_instance, _embedding_instance
        except Exception as e:
            logger.warning('Failed loading %s (%s). Rebuilding fresh model.', MODEL_PATH, e)

    _embedding_instance = make_embedding()
    _siamese_instance = make_siamese_model(_embedding_instance)
    return _siamese_instance, _embedding_instance


# ── High-Level Siamese Enrollment & Verification ─────────────────────────────

def _extract_frame_vector(img_rgb: np.ndarray) -> np.ndarray | None:
    """
    Extract a normalized facial embedding vector from an RGB image.
    Delegates to the high-performance SFace / Haar cascade extractor in face_utils.
    Returns unit-normalized float64 array, or None if extraction fails.
    """
    from .face_utils import _extract_frame_embedding
    return _extract_frame_embedding(img_rgb)


def enroll_siamese_template(frames_b64: list, challenge: str = 'blink', check_liveness: bool = False) -> list:
    """
    Extract Siamese embedding vectors from captured frames,
    and return the averaged (spherical centroid) template vector as a list of floats.
    """
    if check_liveness:
        from .face_utils import verify_liveness_and_antispoof
        passed, detail, _ = verify_liveness_and_antispoof(frames_b64, challenge=challenge)
        if not passed:
            raise ValueError(detail)

    valid_embeddings = []

    for b64 in frames_b64:
        img_rgb = _b64_to_rgb(b64)
        vec = _extract_frame_vector(img_rgb)
        if vec is not None:
            valid_embeddings.append(vec)

    if not valid_embeddings:
        raise ValueError('No face could be detected in any of the captured enrollment frames.')

    centroid = np.mean(valid_embeddings, axis=0)
    norm = np.linalg.norm(centroid)
    if norm > 0:
        centroid = centroid / norm

    logger.info(
        'Enrolled doctor Siamese template from %d/%d valid webcam frames.',
        len(valid_embeddings), len(frames_b64)
    )
    return centroid.tolist()


def verify_siamese_face(stored_embedding: list, frames_b64: list, threshold: float = 0.35, challenge: str = 'blink') -> tuple:
    """
    Verify live webcam frames against stored Siamese face template.
    Returns:
      (passed: bool, detail: str, distance: float|None, match_percentage: float)
    """
    from .face_utils import verify_liveness_and_antispoof

    # 1. Multi-tier anti-spoofing & interactive liveness check
    passed_liveness, liveness_detail, _ = verify_liveness_and_antispoof(frames_b64, challenge=challenge)
    if not passed_liveness:
        return False, liveness_detail, None, 0.0

    stored_vec = np.array(stored_embedding, dtype=np.float64)
    s_norm = np.linalg.norm(stored_vec)
    if s_norm > 0:
        stored_vec = stored_vec / s_norm

    candidate_dists = []
    # Sample candidate frames for fast responsive verification; early break if matched
    sample_b64 = [frames_b64[len(frames_b64) // 2], frames_b64[0]] if len(frames_b64) >= 2 else frames_b64
    for b64 in sample_b64:
        img_rgb = _b64_to_rgb(b64)
        cand_vec = _extract_frame_vector(img_rgb)
        if cand_vec is not None:
            dot = np.dot(stored_vec, cand_vec)
            dist = float(np.clip(1.0 - dot, 0.0, 2.0))
            candidate_dists.append(dist)
            if dist <= threshold:
                break

    if not candidate_dists:
        return False, 'no_face_detected: No face could be detected in any of the captured frames.', None, 0.0

    best_dist = float(min(candidate_dists))
    match_percentage = float(np.clip((1.0 - best_dist) * 100.0, 0.0, 100.0))
    passed = best_dist <= threshold

    detail = (
        f'siamese_dist={best_dist:.4f} threshold={threshold:.2f} '
        f'match={match_percentage:.1f}% valid_frames={len(candidate_dists)}/{len(frames_b64)}'
    )
    logger.info('Siamese verification result: passed=%s detail=%s', passed, detail)
    return passed, detail, best_dist, match_percentage

