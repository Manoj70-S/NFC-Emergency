#!/usr/bin/env bash
# Exit on error
set -o errexit

export DEEPFACE_HOME="$PWD"
mkdir -p "$PWD/.deepface/weights"

pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate

if ! python manage.py shell -c "import sys; from api.models import Patient; sys.exit(0 if Patient.objects.exists() else 1)"; then
  echo "Database has no patients; seeding demo HealthTag fixtures..."
  python manage.py seed_dev_data --force
fi

if [ ! -f "$PWD/.deepface/weights/face_recognition_sface_2021dec.onnx" ]; then
  echo "Downloading OpenCV SFace model..."
  curl -L -o "$PWD/.deepface/weights/face_recognition_sface_2021dec.onnx" https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx
fi

if [ ! -f "$PWD/.deepface/weights/facenet_weights.h5" ]; then
  echo "Downloading Facenet weights to persistent app directory..."
  curl -L -o "$PWD/.deepface/weights/facenet_weights.h5" https://github.com/serengil/deepface_models/releases/download/v1.0/facenet_weights.h5
fi

# Copy Haar cascades into cv2 data directory
python -c "import shutil, os, cv2; data_dir = os.path.join(os.path.dirname(cv2.__file__), 'data'); os.makedirs(data_dir, exist_ok=True); [shutil.copy(os.path.join('.deepface', 'weights', f), data_dir) for f in ['haarcascade_frontalface_default.xml', 'haarcascade_eye.xml'] if os.path.exists(os.path.join('.deepface', 'weights', f))]"

# Pre-validate SFace recognizer and Haar cascades
python -c "import cv2; cv2.FaceRecognizerSF.create('.deepface/weights/face_recognition_sface_2021dec.onnx', ''); cv2.CascadeClassifier('.deepface/weights/haarcascade_frontalface_default.xml')"

if [ ! -f face_landmarker.task ]; then
  echo "Downloading MediaPipe Face Landmarker model..."
  curl -L -o face_landmarker.task https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task
fi


