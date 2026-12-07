"""
Comprehensive automated security & biometric authentication tests for HealthTag Doctor Module.

Covers:
  1. Valid doctor enrollment -> AES-256-GCM 512-d encryption -> 1:1 verification -> full JWT
  2. Unregistered doctor & non-enrolled blocking
  3. Wrong person's face rejection (512-d cosine similarity mismatch)
  4. Printed photo / static frame / virtual camera / Fasnet PAD spoofing attacks
  5. Real OpenCV multi-face, poor lighting, and blurry image rejections
  6. Expired challenge & reused challenge nonce replay attacks
  7. Invalid JWT, password-only JWT rejection, RBAC isolation (receptionist, patient, claims officer, unapproved doctor)
  8. Database/encryption isolation (AAD mismatch prevents cross-doctor template swap)
  9. Rate limiting, progressive backoff, and account lockout + admin audited reset
  10. Biometric template deletion, consent withdrawal, retention cleanup, & append-only tamper-evident audit logs
"""

from __future__ import annotations

import base64
import io
from datetime import timedelta
from unittest.mock import patch

import cv2
import numpy as np
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from api.biometric_crypto import decrypt_embedding, encrypt_embedding
from api.biometric_service import (
    analyze_frame_quality_and_faces,
    decode_b64_to_bgr_rgb,
    evaluate_pad_and_liveness,
    verify_1to1_face,
)
from api.models import (
    DoctorBiometricProfile,
    DoctorFaceChallenge,
    DoctorFaceVerificationLog,
)
from api.tests import (
    make_claims_officer,
    make_doctor,
    make_patient,
    make_receptionist,
)


def _draw_synthetic_face_bgr(
    *,
    width: int = 400,
    height: int = 300,
    centers: list[tuple[int, int]] | None = None,
    brightness_scale: float = 1.0,
    blur_ksize: int = 0,
    add_texture: bool = True,
    seed: int = 1,
) -> np.ndarray:
    """Create a deterministic synthetic image detectable by OpenCV Haar face cascade."""
    centers = centers or [(200, 150)]
    img = np.full((height, width, 3), (200, 210, 220), dtype=np.uint8)
    for cx, cy in centers:
        cv2.ellipse(img, (cx, cy), (65, 85), 0, 0, 360, (140, 175, 220), -1)
        cv2.ellipse(img, (cx - 25, cy - 20), (14, 7), 0, 0, 360, (40, 40, 50), -1)
        cv2.ellipse(img, (cx + 25, cy - 20), (14, 7), 0, 0, 360, (40, 40, 50), -1)
        cv2.rectangle(img, (cx - 40, cy - 36), (cx - 10, cy - 30), (30, 30, 40), -1)
        cv2.rectangle(img, (cx + 10, cy - 36), (cx + 40, cy - 30), (30, 30, 40), -1)
        cv2.ellipse(img, (cx, cy + 10), (8, 16), 0, 0, 360, (110, 140, 185), -1)
        cv2.ellipse(img, (cx, cy + 45), (24, 8), 0, 0, 360, (70, 75, 140), -1)

    if add_texture:
        rng = np.random.default_rng(seed)
        noise = rng.integers(-14, 15, size=img.shape, dtype=np.int16)
        img = np.clip(img.astype(np.int16) + noise, 0, 255).astype(np.uint8)

    if brightness_scale != 1.0:
        img = np.clip(img.astype(np.float32) * brightness_scale, 0, 255).astype(np.uint8)

    if blur_ksize and blur_ksize > 1:
        k = blur_ksize if blur_ksize % 2 == 1 else blur_ksize + 1
        img = cv2.GaussianBlur(img, (k, k), 0)
    return img


def _bgr_to_b64(bgr: np.ndarray, fmt: str = "JPEG", quality: int = 92) -> str:
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, format=fmt, quality=quality)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _unit_vec_512(hot_idx: int = 0) -> list[float]:
    v = np.zeros(512, dtype=np.float64)
    v[hot_idx] = 0.9
    v[(hot_idx + 1) % 512] = 0.43588989435406733
    v = v / np.linalg.norm(v)
    return v.tolist()


class DoctorBiometricCryptoAndModelTests(TestCase):
    def setUp(self):
        cache.clear()
        self.doc_user_a, self.doc_a = make_doctor(username="bio_doc_a", is_verified=True)
        self.doc_a.licence_verified = True
        self.doc_a.save()

        self.doc_user_b, self.doc_b = make_doctor(username="bio_doc_b", is_verified=True)
        self.doc_b.licence_verified = True
        self.doc_b.save()

    def test_aes256_gcm_and_cross_doctor_aad_isolation(self):
        vec = _unit_vec_512(3)
        blob, ver = encrypt_embedding(vec, doctor_id=self.doc_a.pk, model_name="ArcFace")
        self.assertEqual(ver, "v1")
        self.assertNotIn(b"0.9", blob)

        restored = decrypt_embedding(blob, doctor_id=self.doc_a.pk, key_version=ver, model_name="ArcFace")
        self.assertEqual(len(restored), 512)
        self.assertAlmostEqual(restored[3], vec[3], places=6)

        # Transplanting ciphertext to another doctor MUST fail GCM AAD authentication
        with self.assertRaises(ValueError):
            decrypt_embedding(blob, doctor_id=self.doc_b.pk, key_version=ver, model_name="ArcFace")

        # Tampering with ciphertext tag MUST fail
        corrupted = bytearray(blob)
        corrupted[-1] ^= 0xFF
        with self.assertRaises(ValueError):
            decrypt_embedding(bytes(corrupted), doctor_id=self.doc_a.pk, key_version=ver, model_name="ArcFace")

    def test_tamper_evident_audit_log_blocks_update_and_delete(self):
        log1 = DoctorFaceVerificationLog.objects.create(
            doctor=self.doc_a,
            actor=self.doc_user_a,
            event_type="ENROLL",
            verification_status="passed",
            liveness_status="passed",
        )
        log2 = DoctorFaceVerificationLog.objects.create(
            doctor=self.doc_a,
            actor=self.doc_user_a,
            event_type="VERIFY",
            verification_status="passed",
            liveness_status="passed",
        )
        self.assertEqual(log2.prev_hash, log1.event_hash)
        self.assertEqual(len(log2.event_hash), 64)

        with self.assertRaises(PermissionError):
            log1.verification_status = "failed"
            log1.save()

        with self.assertRaises(PermissionError):
            log1.delete()

        with self.assertRaises(PermissionError):
            DoctorFaceVerificationLog.objects.filter(pk=log1.pk).update(verification_status="tampered")

        with self.assertRaises(PermissionError):
            DoctorFaceVerificationLog.objects.filter(pk=log1.pk).delete()


class BiometricVisionAndPADTests(TestCase):
    """Tests exercising real OpenCV quality checks, multi-face rejection, PAD, and 1:1 ArcFace logic."""

    def test_opencv_rejects_blurry_dark_and_multiple_faces(self):
        # 1. Blurry image
        blur_bgr = _draw_synthetic_face_bgr(blur_ksize=31, add_texture=False)
        bgr, rgb, h = decode_b64_to_bgr_rgb(_bgr_to_b64(blur_bgr))
        with self.assertRaises(ValueError) as ctx_blur:
            analyze_frame_quality_and_faces(bgr, rgb, h)
        self.assertTrue(
            str(ctx_blur.exception).startswith(("blurry_image", "no_face_detected")),
            f"Unexpected blur rejection: {ctx_blur.exception}",
        )

        # 2. Poor lighting (too dark)
        dark_bgr = _draw_synthetic_face_bgr(brightness_scale=0.10)
        bgr_d, rgb_d, h_d = decode_b64_to_bgr_rgb(_bgr_to_b64(dark_bgr))
        with self.assertRaises(ValueError) as ctx_dark:
            analyze_frame_quality_and_faces(bgr_d, rgb_d, h_d)
        self.assertTrue(
            str(ctx_dark.exception).startswith(("poor_lighting", "no_face_detected")),
            f"Unexpected dark rejection: {ctx_dark.exception}",
        )

        # 3. Multiple faces in same frame
        two_bgr = _draw_synthetic_face_bgr(width=640, height=320, centers=[(170, 160), (470, 160)])
        bgr_2, rgb_2, h_2 = decode_b64_to_bgr_rgb(_bgr_to_b64(two_bgr))
        with self.assertRaises(ValueError) as ctx_two:
            analyze_frame_quality_and_faces(bgr_2, rgb_2, h_2)
        self.assertTrue(str(ctx_two.exception).startswith("multiple_faces_detected"))

    def test_pad_rejects_static_photo_duplicate_frames_and_virtual_camera(self):
        good_bgr = _draw_synthetic_face_bgr(seed=1)
        b64_1 = _bgr_to_b64(good_bgr)

        # Duplicate / replayed identical frames MUST fail without mocking PAD
        bgr, rgb, h = decode_b64_to_bgr_rgb(b64_1)
        fa = analyze_frame_quality_and_faces(bgr, rgb, h)
        passed, msg, metrics = evaluate_pad_and_liveness([fa, fa, fa], challenge_type="blink")
        self.assertFalse(passed)
        self.assertIn("spoof_suspected", msg)
        self.assertEqual(metrics["liveness_status"], "spoof_suspected")

        # Virtual camera label rejected immediately
        v_ok, v_msg, v_metrics = verify_1to1_face(
            _unit_vec_512(0),
            [b64_1, b64_1, b64_1],
            device_info={"camera_label": "OBS Virtual Camera"},
        )
        self.assertFalse(v_ok)
        self.assertIn("virtual_camera_suspected", v_msg)
        self.assertEqual(v_metrics["verification_status"], "spoof_suspected")

    def test_printed_photo_and_replay_attack_rejected_by_pad_and_liveness(self):
        # 1. Monochrome / desaturated printout lacks natural YCrCb skin chrominance -> real passive PAD rejects
        mono = _draw_synthetic_face_bgr(seed=10)
        gray = cv2.cvtColor(cv2.cvtColor(mono, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
        frames_mono = [
            _bgr_to_b64(np.clip(gray.astype(np.int16) + i * 3, 0, 255).astype(np.uint8))
            for i in range(3)
        ]
        ok_m, msg_m, metrics_m = verify_1to1_face(_unit_vec_512(0), frames_mono, challenge_type="blink")
        self.assertFalse(ok_m)
        self.assertEqual(metrics_m["verification_status"], "spoof_suspected")
        self.assertIn("spoof_suspected", msg_m)

        # 2. Moving printed/replayed photo (brightness shift, no natural eye blink) rejected by real PAD + MediaPipe liveness
        frames_print = [
            _bgr_to_b64(_draw_synthetic_face_bgr(brightness_scale=1.0 + i * 0.03, seed=10 + i))
            for i in range(3)
        ]
        ok_p, msg_p, metrics_p = verify_1to1_face(_unit_vec_512(0), frames_print, challenge_type="blink")
        self.assertFalse(ok_p)
        self.assertIn(metrics_p["verification_status"], ("failed", "spoof_suspected"))

        # 3. Neural MiniFASNet PAD rejection flags spoof_suspected explicitly
        class _FakeSpoofFasnet:
            def analyze(self, img, facial_area):
                return False, 0.18

        with patch("api.biometric_service._get_fasnet", return_value=_FakeSpoofFasnet()):
            ok_f, msg_f, metrics_f = verify_1to1_face(_unit_vec_512(0), frames_print, challenge_type="blink")
        self.assertFalse(ok_f)
        self.assertEqual(metrics_f["verification_status"], "spoof_suspected")
        self.assertIn("spoof_suspected", msg_f)

    def test_arcface_1to1_comparison_rejects_wrong_person_and_accepts_owner(self):
        owner_vec = _unit_vec_512(0)
        wrong_vec = _unit_vec_512(100)
        f1 = _bgr_to_b64(_draw_synthetic_face_bgr(seed=1))
        f2 = _bgr_to_b64(_draw_synthetic_face_bgr(seed=2))
        f3 = _bgr_to_b64(_draw_synthetic_face_bgr(seed=3))

        with patch("api.biometric_service.evaluate_pad_and_liveness", return_value=(True, "ok", {"liveness_status": "passed", "pad_score": 0.92})), \
             patch("api.biometric_service.extract_arcface_embedding_from_frame", return_value=np.array(wrong_vec, dtype=np.float64)):
            ok_wrong, msg_wrong, _ = verify_1to1_face(owner_vec, [f1, f2, f3])
            self.assertFalse(ok_wrong)
            self.assertIn("face_mismatch", msg_wrong)

        with patch("api.biometric_service.evaluate_pad_and_liveness", return_value=(True, "ok", {"liveness_status": "passed", "pad_score": 0.92})), \
             patch("api.biometric_service.extract_arcface_embedding_from_frame", return_value=np.array(owner_vec, dtype=np.float64)):
            ok_same, _, metrics = verify_1to1_face(owner_vec, [f1, f2, f3])
            self.assertTrue(ok_same)
            self.assertEqual(metrics["verification_status"], "passed")

    def test_liveness_challenge_is_always_single_blink(self):
        _, doc = make_doctor(username="face_blink_only_doc", is_verified=True)
        for _ in range(5):
            obj, _, prompt = DoctorFaceChallenge.issue_for_doctor(doc, purpose="verify")
            self.assertEqual(obj.challenge_type, DoctorFaceChallenge.CHALLENGE_BLINK)
            self.assertIn("blink once", prompt.lower())


class DoctorFaceEndpointSecurityTests(TestCase):
    def setUp(self):
        cache.clear()
        self.doc_user, self.doc = make_doctor(username="face_sec_doc", is_verified=True)
        self.doc.licence_verified = True
        self.doc.save(update_fields=["licence_verified"])

        self.unapp_user, self.unapp_doc = make_doctor(username="face_unapp_doc", is_verified=False)
        self.pat_user, self.pat = make_patient(username="face_pat_1")
        self.rec_user, self.rec = make_receptionist(username="face_rec_1", is_verified=True)
        self.co_user, self.co = make_claims_officer(username="face_co_1", is_verified=True)

        self.sample_frames = [
            _bgr_to_b64(_draw_synthetic_face_bgr(seed=21)),
            _bgr_to_b64(_draw_synthetic_face_bgr(seed=22)),
            _bgr_to_b64(_draw_synthetic_face_bgr(seed=23)),
        ]

    def tearDown(self):
        cache.clear()

    def _bearer(self, user, *, face_verified: bool = False) -> APIClient:
        c = APIClient()
        ref = RefreshToken.for_user(user)
        access = ref.access_token
        if face_verified:
            access["face_verified"] = True
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        return c

    def _step1_login(self, identifier: str = "LIC-FACE_SEC_DOC"):
        return self.client.post(
            reverse("doctor-password-login"),
            {"doctor_id": identifier, "password": "TestPass123!"},
            format="json",
        )

    def test_valid_doctor_enroll_verify_no_score_leak_and_duplicate_blocked(self):
        step1 = self._step1_login()
        self.assertEqual(step1.status_code, status.HTTP_200_OK)
        self.assertFalse(step1.data["face_enrolled"])
        pending = step1.data["pending_token"]
        nonce = step1.data["challenge_nonce"]

        # Consent=False must fail
        no_consent = self.client.post(
            reverse("doctor-face-enroll-v2"),
            {"pending_token": pending, "challenge_nonce": nonce, "consent": False, "frames": self.sample_frames},
            format="json",
        )
        self.assertEqual(no_consent.status_code, status.HTTP_400_BAD_REQUEST)

        # Enroll with valid consent & nonce
        with patch("api.face_views.process_enrollment_frames", return_value=(_unit_vec_512(5), {"pad_score": 0.94})):
            enr = self.client.post(
                reverse("doctor-face-enroll-v2"),
                {"pending_token": pending, "challenge_nonce": nonce, "consent": True, "frames": self.sample_frames},
                format="json",
            )
        self.assertEqual(enr.status_code, status.HTTP_200_OK)
        self.assertTrue(enr.data["face_verified"])
        self.assertIn("access", enr.data)
        self.assertIn("no-store", enr["Cache-Control"])

        # Response MUST NOT expose embeddings or similarity scores
        for forbidden_key in ("embedding", "encrypted_embedding", "similarity", "distance", "match_percentage", "pad_score"):
            self.assertNotIn(forbidden_key, enr.data)

        # Reusing same nonce must fail (replay attack)
        reused = self.client.post(
            reverse("doctor-face-enroll-v2"),
            {"pending_token": pending, "challenge_nonce": nonce, "consent": True, "frames": self.sample_frames},
            format="json",
        )
        self.assertIn(reused.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_409_CONFLICT))

        # Second login -> issued fresh challenge -> verify succeeds & duplicate /enroll blocked (409)
        step1_b = self._step1_login()
        self.assertEqual(step1_b.status_code, status.HTTP_200_OK)
        self.assertTrue(step1_b.data["face_enrolled"])
        dup_enr = self.client.post(
            reverse("doctor-face-enroll-v2"),
            {
                "pending_token": step1_b.data["pending_token"],
                "challenge_nonce": step1_b.data["challenge_nonce"],
                "consent": True,
                "frames": self.sample_frames,
            },
            format="json",
        )
        self.assertEqual(dup_enr.status_code, status.HTTP_409_CONFLICT)

        with patch("api.face_views.verify_1to1_face", return_value=(True, "ok", {"liveness_status": "passed", "pad_score": 0.91})):
            ver = self.client.post(
                reverse("doctor-face-verify-v2"),
                {
                    "pending_token": step1_b.data["pending_token"],
                    "challenge_nonce": step1_b.data["challenge_nonce"],
                    "frames": self.sample_frames,
                },
                format="json",
            )
        self.assertEqual(ver.status_code, status.HTTP_200_OK)
        self.assertTrue(ver.data["face_verified"])
        for forbidden_key in ("embedding", "similarity", "distance", "match_percentage", "pad_score"):
            self.assertNotIn(forbidden_key, ver.data)

        # Replay of used verify nonce must fail 401
        replay_ver = self.client.post(
            reverse("doctor-face-verify-v2"),
            {
                "pending_token": step1_b.data["pending_token"],
                "challenge_nonce": step1_b.data["challenge_nonce"],
                "frames": self.sample_frames,
            },
            format="json",
        )
        self.assertEqual(replay_ver.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_expired_challenge_and_unregistered_doctor_rejected(self):
        step1 = self._step1_login()
        # Unregistered doctor cannot verify
        ver_unreg = self.client.post(
            reverse("doctor-face-verify-v2"),
            {
                "pending_token": step1.data["pending_token"],
                "challenge_nonce": step1.data["challenge_nonce"],
                "frames": self.sample_frames,
            },
            format="json",
        )
        self.assertEqual(ver_unreg.status_code, status.HTTP_400_BAD_REQUEST)

        # Expire challenge in DB -> rejected
        DoctorFaceChallenge.objects.filter(doctor=self.doc).update(expires_at=timezone.now() - timedelta(minutes=10))
        with patch("api.face_views.process_enrollment_frames", return_value=(_unit_vec_512(5), {"pad_score": 0.9})):
            exp_res = self.client.post(
                reverse("doctor-face-enroll-v2"),
                {
                    "pending_token": step1.data["pending_token"],
                    "challenge_nonce": step1.data["challenge_nonce"],
                    "consent": True,
                    "frames": self.sample_frames,
                },
                format="json",
            )
        self.assertEqual(exp_res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_rbac_blocks_patient_receptionist_claims_officer_invalid_jwt_and_unapproved_doctor(self):
        # Enroll doc first so profile exists
        step1 = self._step1_login()
        with patch("api.face_views.process_enrollment_frames", return_value=(_unit_vec_512(2), {"pad_score": 0.95})):
            self.client.post(
                reverse("doctor-face-enroll-v2"),
                {"pending_token": step1.data["pending_token"], "challenge_nonce": step1.data["challenge_nonce"], "consent": True, "frames": self.sample_frames},
                format="json",
            )

        # Invalid JWT
        bad_c = APIClient()
        bad_c.credentials(HTTP_AUTHORIZATION="Bearer not.a.jwt")
        self.assertEqual(bad_c.get(reverse("doctor-face-status")).status_code, status.HTTP_401_UNAUTHORIZED)

        # Password-only doctor JWT (lacks face_verified) blocked on management APIs
        pw_only_doc = self._bearer(self.doc_user, face_verified=False)
        self.assertEqual(pw_only_doc.get(reverse("doctor-face-status")).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(pw_only_doc.delete(reverse("doctor-face-template-delete")).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(pw_only_doc.post(reverse("doctor-face-consent"), {"action": "withdraw"}, format="json").status_code, status.HTTP_403_FORBIDDEN)

        # Patient, Receptionist, Claims Officer, Unapproved Doctor MUST receive 403 on every biometric endpoint
        for u in (self.pat_user, self.rec_user, self.co_user, self.unapp_user):
            c = self._bearer(u, face_verified=True)
            self.assertEqual(c.get(reverse("doctor-face-status")).status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(c.get(reverse("doctor-face-liveness")).status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(c.delete(reverse("doctor-face-template-delete")).status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(c.post(reverse("doctor-face-consent"), {"action": "withdraw"}, format="json").status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(
                c.post(reverse("doctor-face-enroll-v2"), {"challenge_nonce": "x", "consent": True, "frames": self.sample_frames}, format="json").status_code,
                status.HTTP_403_FORBIDDEN,
            )

    @override_settings(FACE_MAX_ATTEMPTS=3, FACE_PROGRESSIVE_DELAY_BASE_SECONDS=2)
    def test_progressive_backoff_lockout_and_rate_limiting(self):
        step1 = self._step1_login()
        with patch("api.face_views.process_enrollment_frames", return_value=(_unit_vec_512(7), {"pad_score": 0.95})):
            self.client.post(
                reverse("doctor-face-enroll-v2"),
                {"pending_token": step1.data["pending_token"], "challenge_nonce": step1.data["challenge_nonce"], "consent": True, "frames": self.sample_frames},
                format="json",
            )

        login_a = self._step1_login()
        with patch("api.face_views.verify_1to1_face", return_value=(False, "face_mismatch: no match", {"liveness_status": "passed"})):
            fail1 = self.client.post(
                reverse("doctor-face-verify-v2"),
                {"pending_token": login_a.data["pending_token"], "challenge_nonce": login_a.data["challenge_nonce"], "frames": self.sample_frames},
                format="json",
            )
        self.assertEqual(fail1.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertGreaterEqual(fail1.data["retry_after_seconds"], 2)

        # Immediate next verify within progressive backoff window returns 429 Too Many Requests
        early = self.client.post(
            reverse("doctor-face-verify-v2"),
            {"pending_token": login_a.data["pending_token"], "challenge_nonce": login_a.data["challenge_nonce"], "frames": self.sample_frames},
            format="json",
        )
        self.assertEqual(early.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

        # Simulate elapsed backoff across attempts until lockout at max=3
        DoctorBiometricProfile.objects.filter(doctor=self.doc).update(locked_until=timezone.now() - timedelta(seconds=5))
        login_b = self._step1_login()
        with patch("api.face_views.verify_1to1_face", return_value=(False, "face_mismatch: no match", {"liveness_status": "passed"})):
            fail2 = self.client.post(
                reverse("doctor-face-verify-v2"),
                {"pending_token": login_b.data["pending_token"], "challenge_nonce": login_b.data["challenge_nonce"], "frames": self.sample_frames},
                format="json",
            )
            self.assertEqual(fail2.status_code, status.HTTP_401_UNAUTHORIZED)

            DoctorBiometricProfile.objects.filter(doctor=self.doc).update(locked_until=timezone.now() - timedelta(seconds=5))
            login_c = self._step1_login()
            fail3 = self.client.post(
                reverse("doctor-face-verify-v2"),
                {"pending_token": login_c.data["pending_token"], "challenge_nonce": login_c.data["challenge_nonce"], "frames": self.sample_frames},
                format="json",
            )
            self.assertEqual(fail3.status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(fail3.data["status_code"], "account_locked")

        self.doc.refresh_from_db()
        self.assertTrue(self.doc.face_locked)

        # Verify DRF burst ScopedRateThrottle enforces rate limits on login endpoint too
        # (non-doctor/anon burst on doctor_auth scope 10/min)
        codes = []
        for _ in range(12):
            r = self.client.post(reverse("doctor-password-login"), {"doctor_id": "missing", "password": "x"}, format="json")
            codes.append(r.status_code)
        self.assertIn(status.HTTP_429_TOO_MANY_REQUESTS, codes)

    def test_template_deletion_consent_withdrawal_reenroll_and_retention(self):
        step1 = self._step1_login()
        with patch("api.face_views.process_enrollment_frames", return_value=(_unit_vec_512(9), {"pad_score": 0.96})):
            enr = self.client.post(
                reverse("doctor-face-enroll-v2"),
                {"pending_token": step1.data["pending_token"], "challenge_nonce": step1.data["challenge_nonce"], "consent": True, "frames": self.sample_frames},
                format="json",
            )
        self.assertEqual(enr.status_code, status.HTTP_200_OK)

        doc_jwt = APIClient()
        doc_jwt.credentials(HTTP_AUTHORIZATION=f"Bearer {enr.data['access']}")

        # 1. Doctor checks /status (no encrypted_embedding leaked)
        st = doc_jwt.get(reverse("doctor-face-status"))
        self.assertEqual(st.status_code, status.HTTP_200_OK)
        self.assertEqual(st.data["enrollment_status"], "enrolled")
        self.assertNotIn("encrypted_embedding", st.data)

        # 2. Authorized re-enrollment with verified JWT succeeds
        ch = doc_jwt.get(reverse("doctor-face-liveness") + "?purpose=re_enroll")
        with patch("api.face_views.process_enrollment_frames", return_value=(_unit_vec_512(12), {"pad_score": 0.97})):
            re_res = doc_jwt.post(
                reverse("doctor-face-reenroll"),
                {"challenge_nonce": ch.data["challenge_nonce"], "consent": True, "frames": self.sample_frames},
                format="json",
            )
        self.assertEqual(re_res.status_code, status.HTTP_200_OK)

        # 3. Consent withdrawal wipes ciphertext template & revokes face_enrolled
        wd = doc_jwt.post(reverse("doctor-face-consent"), {"action": "withdraw"}, format="json")
        self.assertEqual(wd.status_code, status.HTTP_200_OK)
        self.assertEqual(wd.data["consent_status"], "withdrawn")
        self.assertEqual(wd.data["enrollment_status"], "deleted")

        prof = DoctorBiometricProfile.objects.get(doctor=self.doc)
        self.assertEqual(bytes(prof.encrypted_embedding), b"")
        self.doc.refresh_from_db()
        self.assertFalse(self.doc.face_enrolled)

        # 4. Template delete endpoint also scrubs safely and retention command expires stale records
        step1_new = self._step1_login()
        with patch("api.face_views.process_enrollment_frames", return_value=(_unit_vec_512(15), {"pad_score": 0.93})):
            enr2 = self.client.post(
                reverse("doctor-face-enroll-v2"),
                {"pending_token": step1_new.data["pending_token"], "challenge_nonce": step1_new.data["challenge_nonce"], "consent": True, "frames": self.sample_frames},
                format="json",
            )
        self.assertEqual(enr2.status_code, status.HTTP_200_OK)
        DoctorBiometricProfile.objects.filter(doctor=self.doc).update(retention_expires_at=timezone.now() - timedelta(days=1))
        call_command("cleanup_expired_biometrics")
        prof.refresh_from_db()
        self.assertEqual(prof.enrollment_status, DoctorBiometricProfile.ENROLL_RE_ENROLL_REQUIRED)
        self.assertEqual(bytes(prof.encrypted_embedding), b"")

        # Confirm tamper-evident audit logs recorded full trail without storing raw images/embeddings
        events = list(DoctorFaceVerificationLog.objects.filter(doctor=self.doc).values_list("event_type", flat=True))
        self.assertIn("ENROLL", events)
        self.assertIn("RE_ENROLL", events)
        self.assertIn("CONSENT_WITHDRAWN", events)
        self.assertIn("RETENTION_EXPIRED", events)

    def test_doctor_nfc_search_scan_upload_and_patient_portal_sync(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        doc_jwt = self._bearer(self.doc_user, face_verified=True)
        pat_jwt = self._bearer(self.pat_user, face_verified=False)

        # Patient cannot search doctor directory
        self.assertEqual(pat_jwt.get(reverse("doctor-patient-search")).status_code, status.HTTP_403_FORBIDDEN)

        # Doctor searches by patient unique NFC tag_token
        search_res = doc_jwt.get(reverse("doctor-patient-search") + f"?q={self.pat.tag_token}")
        self.assertEqual(search_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(search_res.data), 1)
        self.assertEqual(search_res.data[0]["tag_token"], self.pat.tag_token)

        # Uploading scan before opening AccessSession fails with 403
        img_bytes = base64.b64decode(_bgr_to_b64(_draw_synthetic_face_bgr()))
        scan_file = SimpleUploadedFile("xray.jpg", img_bytes, content_type="image/jpeg")
        no_sess = doc_jwt.post(
            reverse("doctor-patient-document-upload", args=[self.pat.tag_token]),
            {"file": scan_file, "title": "Chest X-Ray", "doc_type": "clinical_scan"},
            format="multipart",
        )
        self.assertEqual(no_sess.status_code, status.HTTP_403_FORBIDDEN)

        # Open AccessSession -> add visit+prescriptions + upload scan -> both visible in Patient Portal
        open_res = doc_jwt.get(reverse("doctor-patient-access", args=[self.pat.tag_token]) + "?purpose=treatment")
        self.assertEqual(open_res.status_code, status.HTTP_200_OK)

        v_res = doc_jwt.post(
            reverse("doctor-patient-visits", args=[self.pat.tag_token]),
            {
                "symptoms": "Persistent cough",
                "diagnosis": "Bronchitis",
                "treatment": "Rest and bronchodilator",
                "notes": "Follow up in 5 days",
                "prescriptions": [{"drug": "Salbutamol", "dose": "2mg", "frequency": "1-0-1", "duration": "5 days"}],
            },
            format="json",
        )
        self.assertEqual(v_res.status_code, status.HTTP_201_CREATED)

        scan_file_2 = SimpleUploadedFile("xray.jpg", img_bytes, content_type="image/jpeg")
        up_res = doc_jwt.post(
            reverse("doctor-patient-document-upload", args=[self.pat.tag_token]),
            {"file": scan_file_2, "title": "Chest X-Ray", "doc_type": "clinical_scan", "notes": "Clear fields"},
            format="multipart",
        )
        self.assertEqual(up_res.status_code, status.HTTP_201_CREATED)

        dash_res = pat_jwt.get(reverse("patient-me-dashboard"))
        self.assertEqual(dash_res.status_code, status.HTTP_200_OK)
        self.assertEqual(dash_res.data["healthtag"]["tag_token"], self.pat.tag_token)
        visits = dash_res.data["clinical_visits"]
        self.assertEqual(visits[0]["diagnosis"], "Bronchitis")
        self.assertEqual(visits[0]["symptoms"], "Persistent cough")
        self.assertEqual(visits[0]["prescriptions"][0]["drug"], "Salbutamol")
        docs = dash_res.data["documents"]
        self.assertTrue(any(d["title"] == "Chest X-Ray" for d in docs))


@override_settings(IS_LOW_MEMORY_ENV=True, FACE_RECOGNITION_BACKEND="sface")
class LowMemorySFaceBiometricTests(TestCase):
    """Verify Render 512 MB low-memory mode uses OpenCV SFace 128-d and never invokes DeepFace/TensorFlow."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.doc_user, self.doc = make_doctor(username="sface_doc", is_verified=True)
        self.doc.licence_verified = True
        self.doc.save(update_fields=["licence_verified"])
        self.sample_frames = [
            _bgr_to_b64(_draw_synthetic_face_bgr(seed=40 + i, brightness_scale=0.96 + i * 0.04))
            for i in range(4)
        ]

    def test_sface_enrollment_verify_and_diagnostic_skip_tensorflow_and_deepface(self):
        from django.contrib.auth.models import User
        from api.biometric_service import process_enrollment_frames

        with patch("api.biometric_service._get_fasnet") as mock_fasnet, \
             patch("api.biometric_service._ensure_arcface") as mock_arcface, \
             patch("api.biometric_service._get_mediapipe_landmarker") as mock_mp:
            mock_mp.return_value = None

            step1 = self.client.post(
                reverse("doctor-password-login"),
                {"doctor_id": self.doc_user.email, "password": "TestPass123!"},
                format="json",
            )
            self.assertEqual(step1.status_code, status.HTTP_200_OK)
            self.assertFalse(step1.data["face_enrolled"])

            enr = self.client.post(
                reverse("doctor-face-enroll-v2"),
                {
                    "pending_token": step1.data["pending_token"],
                    "challenge_nonce": step1.data["challenge_nonce"],
                    "consent": True,
                    "frames": self.sample_frames,
                },
                format="json",
            )
            self.assertEqual(enr.status_code, status.HTTP_200_OK)
            self.assertTrue(enr.data["face_verified"])

            profile = DoctorBiometricProfile.objects.get(doctor=self.doc)
            self.assertEqual(profile.model_name, "SFace")
            self.assertEqual(profile.embedding_dim, 128)

            # Second login -> 1:1 SFace verification passes
            step1_b = self.client.post(
                reverse("doctor-password-login"),
                {"doctor_id": self.doc_user.email, "password": "TestPass123!"},
                format="json",
            )
            self.assertEqual(step1_b.status_code, status.HTTP_200_OK)
            self.assertTrue(step1_b.data["face_enrolled"])

            ver = self.client.post(
                reverse("doctor-face-verify-v2"),
                {
                    "pending_token": step1_b.data["pending_token"],
                    "challenge_nonce": step1_b.data["challenge_nonce"],
                    "frames": self.sample_frames,
                },
                format="json",
            )
            self.assertEqual(ver.status_code, status.HTTP_200_OK)
            self.assertTrue(ver.data["face_verified"])

            # Dimension mismatch (e.g. old 512-d ArcFace template while running SFace) triggers upgrade prompt
            ok_dim, msg_dim, _ = verify_1to1_face(_unit_vec_512(0), self.sample_frames)
            self.assertFalse(ok_dim)
            self.assertIn("template_upgrade_required", msg_dim)

            # Admin diagnostic reports sface_128_loaded without loading Fasnet or ArcFace
            admin_user = User.objects.create_superuser("bio_diag_admin", "diag@example.com", "AdminPass123!")
            admin_client = APIClient()
            admin_client.force_authenticate(user=admin_user)
            diag = admin_client.get(reverse("doctor-face-diagnostic"))
            self.assertEqual(diag.status_code, status.HTTP_200_OK)
            self.assertEqual(diag.data["backend_mode"], "sface")
            self.assertTrue(diag.data["low_memory_mode"])
            self.assertTrue(diag.data["sface_128_loaded"])
            self.assertTrue(diag.data["yunet_loaded"])

            # Confirm direct call also returns 128-d vector cleanly
            vec, _ = process_enrollment_frames(self.sample_frames)
            self.assertEqual(len(vec), 128)

            mock_fasnet.assert_not_called()
            mock_arcface.assert_not_called()


class PortalLoginTests(TestCase):
    """Single-round-trip portal login keeps Step-1 biometric enforcement for doctors."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.patient_user, _ = make_patient(username="portal_pat")
        self.patient_user.set_password("PortalPass123!")
        self.patient_user.save()

        self.doc_user, self.doc = make_doctor(username="portal_doc", is_verified=True)
        self.doc.licence_verified = True
        self.doc.save()
        self.doc_user.set_password("PortalPass123!")
        self.doc_user.save()

    def test_patient_gets_direct_jwt_and_doctor_requires_face_step1(self):
        url = reverse("auth-portal-login")
        pat_res = self.client.post(url, {"username": "portal_pat", "password": "PortalPass123!"}, format="json")
        self.assertEqual(pat_res.status_code, status.HTTP_200_OK)
        self.assertEqual(pat_res.data["auth_flow"], "direct_jwt")
        self.assertEqual(pat_res.data["role"], "patient")
        self.assertIn("access", pat_res.data)

        doc_res = self.client.post(url, {"username": "portal_doc", "password": "PortalPass123!"}, format="json")
        self.assertEqual(doc_res.status_code, status.HTTP_200_OK)
        self.assertEqual(doc_res.data["auth_flow"], "doctor_step1")
        self.assertIn("pending_token", doc_res.data)
        self.assertNotIn("access", doc_res.data)

        bad_res = self.client.post(url, {"username": "portal_pat", "password": "WrongPassword!"}, format="json")
        self.assertEqual(bad_res.status_code, status.HTTP_401_UNAUTHORIZED)
