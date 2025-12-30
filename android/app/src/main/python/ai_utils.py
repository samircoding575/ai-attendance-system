import numpy as np
from PIL import Image
import io
import base64
from tflite_runtime.interpreter import Interpreter
import os
import math
import threading
import cv2 
# =======================================
# 🔹 Configuration & Model Paths
# =======================================
# Resolve the absolute directory of the current file
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Paths to TensorFlow Lite models used by the AI pipeline
DETECT_MODEL_PATH = os.path.join(BASE_DIR, "models/face_detection.tflite")
EMBED_MODEL_PATH = os.path.join(BASE_DIR, "models/face_embedding.tflite")
LANDMARK_MODEL_PATH = os.path.join(BASE_DIR, "models/face_landmark.tflite")
IRIS_MODEL_PATH = os.path.join(BASE_DIR, "models/iris_landmark.tflite")

# Emotion classification model (facial expression recognition)
EMOTION_MODEL_PATH = os.path.join(BASE_DIR, "models/face_expression.tflite")

# [NEW] Add Liveness Model Path

# [NEW] Liveness Model Path
LIVENESS_MODEL_PATH = os.path.join(BASE_DIR, "models/2.7_80x80_MiniFASNetV2_float16.tflite")

# ... existing code ...

# Output labels for the emotion model
EMOTION_LABELS = [
    'Neutral', 'Happy', 'Surprise', 'Sad',
    'Angry', 'Disgust', 'Fear', 'Contempt'
]

# =======================================
# 🔹 Landmark Configuration
# =======================================
# Number of facial and iris landmarks produced by the models
NUM_FACE_LANDMARKS = 468
NUM_IRIS_LANDMARKS = 5

# Index ranges for eye landmarks (MediaPipe standard)
LEFT_EYE_START, LEFT_EYE_END = 33, 133
RIGHT_EYE_START, RIGHT_EYE_END = 362, 263

# Key landmarks used for proportional face box calculation
# 234: Left cheek, 454: Right cheek, 1: Nose tip
LM_LEFT_CHEEK = 234
LM_RIGHT_CHEEK = 454
LM_NOSE_TIP = 1

# =======================================
# 🔹 Model Initialization
# =======================================
print("🔄 Loading Interpreters...")

# Global threading lock
# Prevents concurrent access to TFLite interpreters in Flask multi-threaded environment
ai_lock = threading.Lock()

# Face detection interpreter
detect_interpreter = Interpreter(model_path=DETECT_MODEL_PATH)
detect_interpreter.allocate_tensors()
detect_input_details = detect_interpreter.get_input_details()
detect_output_details = detect_interpreter.get_output_details()

# Face embedding interpreter
embedding_interpreter = Interpreter(model_path=EMBED_MODEL_PATH)
embedding_interpreter.allocate_tensors()
embedding_input_details = embedding_interpreter.get_input_details()
embedding_output_details = embedding_interpreter.get_output_details()

# Facial landmark interpreter
landmark_interpreter = Interpreter(model_path=LANDMARK_MODEL_PATH)
landmark_interpreter.allocate_tensors()
landmark_input_details = landmark_interpreter.get_input_details()
landmark_output_details = landmark_interpreter.get_output_details()

# Iris landmark interpreter
iris_interpreter = Interpreter(model_path=IRIS_MODEL_PATH)
iris_interpreter.allocate_tensors()
iris_input_details = iris_interpreter.get_input_details()
iris_output_details = iris_interpreter.get_output_details()

# Emotion classification interpreter
print("🔄 Loading Emotion Interpreter...")
emotion_interpreter = Interpreter(model_path=EMOTION_MODEL_PATH)
emotion_interpreter.allocate_tensors()
emotion_input_details = emotion_interpreter.get_input_details()
emotion_output_details = emotion_interpreter.get_output_details()




# 6. Liveness (CRITICAL FIX: Was missing before)
print(f"   -> Loading Liveness Model from: {LIVENESS_MODEL_PATH}")
liveness_interpreter = Interpreter(model_path=LIVENESS_MODEL_PATH)
liveness_interpreter.allocate_tensors()
liveness_input_details = liveness_interpreter.get_input_details()
liveness_output_details = liveness_interpreter.get_output_details()
print("✅ [AIUtils] All Models Loaded Successfully.\n")


# =======================================
# 🔹 Auto-Detect Output Indices
# =======================================
# Dynamically determine which output tensors correspond to boxes and scores
BOX_IDX, SCORE_IDX = 0, 1
for i, detail in enumerate(detect_output_details):
    shape = detail['shape']
    if len(shape) == 3 and shape[-1] == 4:
        BOX_IDX = i
    elif len(shape) == 2 or (len(shape) == 3 and shape[-1] == 1):
        SCORE_IDX = i

# Landmark output indices (points vs confidence)
LANDMARK_PTS_IDX, LANDMARK_CONF_IDX = 0, 1
for i, detail in enumerate(landmark_output_details):
    if np.prod(detail['shape']) == 1:
        LANDMARK_CONF_IDX = i
    elif np.prod(detail['shape']) > 1000:
        LANDMARK_PTS_IDX = i

# Iris output indices (contours vs pupil)
IRIS_CONTOUR_IDX, IRIS_PUPIL_IDX = 0, 1
for i, detail in enumerate(iris_output_details):
    if detail['shape'][-1] > 200:
        IRIS_CONTOUR_IDX = i
    else:
        IRIS_PUPIL_IDX = i

# =======================================
# 🔹 Helper Functions
# =======================================
def sigmoid(x):
    """Numerically stable sigmoid function."""
    return 1 / (1 + np.exp(-x))


def pil_to_numpy(img_pil, target_size=None, mode="Norm01"):
    """
    Converts a PIL image to a NumPy array with optional resizing and normalization.
    - Norm01: [0, 1]
    - NormNeg11: [-1, 1]
    """
    if target_size:
        img_pil = img_pil.resize(target_size, Image.BILINEAR)

    img_array = np.asarray(img_pil).astype(np.float32)

    if mode == "Norm01":
        img_array /= 255.0
    elif mode == "NormNeg11":
        img_array = (img_array / 127.5) - 1.0

    return img_array


def tighten_box(box, width_scale=0.9, height_scale=0.9):
    """
    Shrinks a detected face bounding box slightly.
    Used as a fallback when landmark refinement fails.
    """
    x1, y1, x2, y2 = box
    w, h = x2 - x1, y2 - y1
    cx, cy = x1 + w // 2, y1 + h // 2

    new_w = int(w * width_scale)
    new_h = int(h * height_scale)

    return [
        max(0, cx - new_w // 2),
        max(0, cy - new_h // 2),
        cx + new_w // 2,
        cy + new_h // 2
    ]


def get_perfect_box_from_landmarks(
    landmarks, image_w, image_h,
    width_factor=1.10, height_ratio=1.25
):
    """
    Builds a proportional face bounding box using cheek and nose landmarks.
    This produces consistent framing regardless of camera distance.
    """
    try:
        if not landmarks or len(landmarks) <= max(LM_LEFT_CHEEK, LM_RIGHT_CHEEK, LM_NOSE_TIP):
            return None

        lx, ly = landmarks[LM_LEFT_CHEEK]
        rx, ry = landmarks[LM_RIGHT_CHEEK]
        nx, ny = landmarks[LM_NOSE_TIP]

        face_width = abs(rx - lx)
        if face_width <= 0:
            return None

        box_width = int(face_width * width_factor)
        box_height = int(box_width * height_ratio)

        cx, cy = nx, ny

        x1 = int(cx - box_width // 2)
        x2 = int(cx + box_width // 2)
        y1 = int(cy - box_height // 2)
        y2 = int(cy + box_height // 2)

        x1 = max(0, x1); y1 = max(0, y1)
        x2 = min(image_w, x2); y2 = min(image_h, y2)

        return [x1, y1, x2, y2]

    except Exception as e:
        print("❌ Error in get_perfect_box_from_landmarks:", e)
        return None

# =======================================
# 🔹 1. Face Detection (Landmark-Refined)
# =======================================
def detect_faces(image_np, conf_threshold=0.65, min_size=30):
    """
    Detects faces using a TFLite model and refines the bounding box
    using facial landmarks when possible.
    """
    h_orig, w_orig, _ = image_np.shape

    input_shape = detect_input_details[0]['shape']
    model_h, model_w = input_shape[1], input_shape[2]

    img_pil = Image.fromarray(np.uint8(image_np))
    img_resized = pil_to_numpy(
        img_pil,
        target_size=(model_w, model_h),
        mode="NormNeg11"
    )

    img_input = np.expand_dims(img_resized, axis=0).astype(np.float32)

    # Thread-safe model inference
    with ai_lock:
        detect_interpreter.set_tensor(detect_input_details[0]['index'], img_input)
        detect_interpreter.invoke()
        boxes = detect_interpreter.get_tensor(
            detect_output_details[BOX_IDX]['index']
        )[0].copy()
        raw_scores = detect_interpreter.get_tensor(
            detect_output_details[SCORE_IDX]['index']
        )[0].copy()

    if len(raw_scores.shape) > 1:
        raw_scores = raw_scores.flatten()

    candidate_boxes = []

    for i, raw_score in enumerate(raw_scores):
        score = sigmoid(raw_score) if (raw_score < 0 or raw_score > 1.0) else raw_score
        if score < conf_threshold:
            continue

        ymin, xmin, ymax, xmax = boxes[i][:4]

        # Normalize coordinates if model outputs absolute values
        if xmax > 1.5 or ymax > 1.5:
            ymin /= model_h; xmin /= model_w
            ymax /= model_h; xmax /= model_w

        real_x1 = int(xmin * w_orig)
        real_y1 = int(ymin * h_orig)
        real_x2 = int(xmax * w_orig)
        real_y2 = int(ymax * h_orig)

        real_x1 = max(0, real_x1); real_y1 = max(0, real_y1)
        real_x2 = min(w_orig, real_x2); real_y2 = min(h_orig, real_y2)

        w_box = real_x2 - real_x1
        h_box = real_y2 - real_y1

        if real_x1 < 10 and real_y1 < 10:
            continue

        if w_box > min_size and h_box > min_size:
            candidate_boxes.append([real_x1, real_y1, real_x2, real_y2])

    # Refinement using landmarks
    if candidate_boxes:
        best_box = max(candidate_boxes, key=lambda b: (b[2]-b[0]) * (b[3]-b[1]))
        landmarks = get_face_landmarks(image_np, best_box)

        if landmarks:
            refined = get_perfect_box_from_landmarks(landmarks, w_orig, h_orig)
            if refined:
                print("✅ Box: Proportional Fit (Cheeks + Nose)")
                return [refined]

        print("⚠️ Box: Rough Detection (Landmarks Failed)")
        return [tighten_box(best_box)]

    # Fallback: assume centered face
    c_x1, c_y1 = int(w_orig * 0.25), int(h_orig * 0.20)
    c_x2, c_y2 = int(w_orig * 0.75), int(h_orig * 0.80)
    center_box = [c_x1, c_y1, c_x2, c_y2]

    landmarks = get_face_landmarks(image_np, center_box)
    if landmarks:
        refined = get_perfect_box_from_landmarks(landmarks, w_orig, h_orig)
        if refined:
            print("✅ Box: Center Fallback Fit")
            return [refined]

    return []

# =======================================
# 🔹 2. Face Landmarks (Thread-Safe)
# =======================================
def get_face_landmarks(image_np, face_box):
    """
    Extracts 468 facial landmarks for a detected face region.
    """
    try:
        x1, y1, x2, y2 = face_box
        h_img, w_img, _ = image_np.shape

        # Pad bounding box to improve landmark stability
        w_box, h_box = x2 - x1, y2 - y1
        pad_x = int(w_box * 0.25)
        pad_y = int(h_box * 0.25)

        crop_x1 = max(0, x1 - pad_x)
        crop_y1 = max(0, y1 - pad_y)
        crop_x2 = min(w_img, x2 + pad_x)
        crop_y2 = min(h_img, y2 + pad_y)

        face_crop = image_np[crop_y1:crop_y2, crop_x1:crop_x2]
        if face_crop.size == 0:
            return []

        input_shape = landmark_input_details[0]['shape']
        target_h, target_w = input_shape[1], input_shape[2]

        face_pil = Image.fromarray(np.uint8(face_crop))
        face_resized = pil_to_numpy(
            face_pil,
            target_size=(target_w, target_h),
            mode="NormNeg11"
        )

        face_input = np.expand_dims(face_resized, axis=0).astype(np.float32)

        with ai_lock:
            landmark_interpreter.set_tensor(landmark_input_details[0]['index'], face_input)
            landmark_interpreter.invoke()
            raw_landmarks = landmark_interpreter.get_tensor(
                landmark_output_details[LANDMARK_PTS_IDX]['index']
            )[0].copy()
            raw_conf = landmark_interpreter.get_tensor(
                landmark_output_details[LANDMARK_CONF_IDX]['index']
            )[0].copy()

        # Reject low-confidence landmark predictions
        if sigmoid(raw_conf.flatten()[-1]) < 0.5:
            return []

        reshaped = raw_landmarks.reshape(NUM_FACE_LANDMARKS, 3)
        landmarks = []

        crop_w = crop_x2 - crop_x1
        crop_h = crop_y2 - crop_y1

        for point in reshaped:
            lx, ly = point[0], point[1]
            if lx > 1.0: lx /= target_w
            if ly > 1.0: ly /= target_h

            real_x = int(crop_x1 + lx * crop_w)
            real_y = int(crop_y1 + ly * crop_h)
            landmarks.append((real_x, real_y))

        return landmarks

    except Exception as e:
        print("❌ Error in get_face_landmarks:", e)
        return []
# =======================================
# 🔹 3. Iris Detection (Thread Safe)
# =======================================

def get_eye_roi(face_landmarks, start_idx, end_idx, image_size):
    """
    Computes a square Region of Interest (ROI) around an eye
    using two landmark indices (start & end of eye contour).
    This ROI is later used for iris landmark detection.
    """
    try:
        # Extract the two eye boundary landmarks
        p_start, p_end = face_landmarks[start_idx], face_landmarks[end_idx]

        # Compute eye center
        cx, cy = (p_start[0] + p_end[0]) / 2, (p_start[1] + p_end[1]) / 2

        # Distance between eye landmarks (eye width proxy)
        dist = math.sqrt(
            (p_end[0] - p_start[0]) ** 2 +
            (p_end[1] - p_start[1]) ** 2
        )

        # Define crop size proportional to eye width
        crop_size = dist * 2.3

        # Build ROI box centered on the eye
        x1, y1 = int(cx - crop_size / 2), int(cy - crop_size / 2)
        x2, y2 = int(cx + crop_size / 2), int(cy + crop_size / 2)

        w, h = image_size

        # Clamp ROI to image boundaries
        return (
            max(0, x1),
            max(0, y1),
            min(w, x2),
            min(h, y2)
        )

    except Exception:
        # Fail-safe: return empty ROI if landmarks are invalid
        return (0, 0, 0, 0)


def process_iris(image_np, roi):
    """
    Runs iris landmark detection on a cropped eye region.
    Returns pixel coordinates of detected iris landmarks.
    """
    x1, y1, x2, y2 = roi

    # Ignore invalid or too-small regions
    if (x2 - x1) < 5:
        return None

    # Crop eye region
    eye_crop = image_np[y1:y2, x1:x2]

    # Prepare model input
    input_shape = iris_input_details[0]['shape']
    target_h, target_w = input_shape[1], input_shape[2]

    eye_pil = Image.fromarray(np.uint8(eye_crop))
    eye_resized = pil_to_numpy(
        eye_pil,
        target_size=(target_w, target_h),
        mode="Norm01"
    )

    eye_input = np.expand_dims(eye_resized, axis=0).astype(np.float32)

    # Thread-safe inference
    with ai_lock:
        iris_interpreter.set_tensor(iris_input_details[0]['index'], eye_input)
        iris_interpreter.invoke()
        raw_iris = iris_interpreter.get_tensor(
            iris_output_details[IRIS_PUPIL_IDX]['index']
        )[0].copy()

    # Reshape output to landmark format
    reshaped = raw_iris.reshape(NUM_IRIS_LANDMARKS, 3)

    iris_points = []

    # Convert normalized coordinates back to image space
    for point in reshaped:
        px, py = point[0], point[1]
        if px > 1.0: px /= target_w
        if py > 1.0: py /= target_h

        iris_points.append((
            int(x1 + px * (x2 - x1)),
            int(y1 + py * (y2 - y1))
        ))

    return iris_points


def get_iris_landmarks(image_np, face_landmarks):
    """
    Extracts iris landmarks for both eyes using facial landmarks
    as spatial anchors.
    """
    if not face_landmarks or len(face_landmarks) != NUM_FACE_LANDMARKS:
        return None

    h, w, _ = image_np.shape

    # Compute left and right eye ROIs
    l_roi = get_eye_roi(face_landmarks, LEFT_EYE_START, LEFT_EYE_END, (w, h))
    r_roi = get_eye_roi(face_landmarks, RIGHT_EYE_START, RIGHT_EYE_END, (w, h))

    return {
        "left_iris": process_iris(image_np, l_roi),
        "right_iris": process_iris(image_np, r_roi),
        "left_roi": l_roi,
        "right_roi": r_roi
    }

# =======================================
# 🔹 4. Face Embedding (Thread Safe)
# =======================================

def get_face_embedding(image_np, face_box):
    """
    Generates a normalized face embedding vector using
    a MobileFaceNet-style TFLite model.
    """
    try:
        x1, y1, x2, y2 = face_box

        # Ensure bounding box stays within image boundaries
        h_img, w_img, _ = image_np.shape
        x1, y1 = max(0, x1), max(0, y1)
        x2, y2 = min(w_img, x2), min(h_img, y2)

        # Reject invalid bounding boxes
        if x2 <= x1 or y2 <= y1:
            return None

        # Crop face region
        face_crop = image_np[y1:y2, x1:x2]
        face_pil = Image.fromarray(np.uint8(face_crop))

        # Prepare embedding model input
        input_shape = embedding_input_details[0]['shape']
        h, w = input_shape[1], input_shape[2]

        # Standard MobileFaceNet normalization (-1 to 1)
        face_resized = pil_to_numpy(
            face_pil,
            target_size=(w, h),
            mode="NormNeg11"
        )

        face_input = np.expand_dims(face_resized, axis=0).astype(np.float32)

        # Thread-safe inference
        with ai_lock:
            embedding_interpreter.set_tensor(
                embedding_input_details[0]['index'],
                face_input
            )
            embedding_interpreter.invoke()
            embedding = embedding_interpreter.get_tensor(
                embedding_output_details[0]['index']
            )[0].copy()

        # Ensure embedding is a 1D vector
        embedding = embedding.flatten()

        # L2 normalization (critical for Euclidean distance matching)
        norm = np.linalg.norm(embedding)
        if norm == 0:
            return embedding

        return embedding / norm

    except Exception as e:
        print("❌ Error in get_face_embedding:", e)
        return None


def process_and_average_faces(base64_images_list):
    """
    Processes multiple face images and returns:
    - Binary serialized average embedding (for storage)
    - Float vector embedding (for runtime comparison)
    """
    embeddings_list = []

    for img_b64 in base64_images_list:
        try:
            # Strip Base64 prefix if present
            if "," in img_b64:
                img_b64 = img_b64.split(",")[1]

            img_bytes = base64.b64decode(img_b64)
            img_pil = Image.open(io.BytesIO(img_bytes)).convert("RGB")
            img_np = np.array(img_pil)

            # Detect face
            face_boxes = detect_faces(img_np)
            if not face_boxes:
                continue

            # Extract embedding
            embedding = get_face_embedding(img_np, face_boxes[0])
            if embedding is not None:
                embeddings_list.append(embedding)

        except Exception:
            continue

    # Fail if no valid faces were processed
    if not embeddings_list:
        return None, "No faces."

    # Average embeddings for stability
    mean_embedding = np.mean(embeddings_list, axis=0)
    mean_embedding = mean_embedding / np.linalg.norm(mean_embedding)

    return mean_embedding.astype(np.float32).tobytes(), mean_embedding

# =======================================
# 🔹 5. Emotion Detection (FER+ Optimized)
# =======================================

def detect_emotion(image_np, face_box):
    """
    Detects facial emotion using a FER+-style TFLite model.
    Returns emotion label and smile confidence score.
    """
    try:
        x1, y1, x2, y2 = face_box
        h, w, _ = image_np.shape

        # Tight crop improves FER+ accuracy
        pad_x = int((x2 - x1) * 0.05)
        pad_y = int((y2 - y1) * 0.05)

        x1 = max(0, x1 - pad_x); x2 = min(w, x2 + pad_x)
        y1 = max(0, y1 - pad_y); y2 = min(h, y2 + pad_y)

        face_crop = image_np[y1:y2, x1:x2]
        if face_crop.size == 0:
            return "Neutral", 0.0

        # Prepare model input
        input_shape = emotion_input_details[0]['shape']
        target_h, target_w = input_shape[1], input_shape[2]
        wants_grayscale = input_shape[-1] == 1

        face_pil = Image.fromarray(np.uint8(face_crop))
        if wants_grayscale:
            face_pil = face_pil.convert("L")

        face_resized = face_pil.resize((target_w, target_h), Image.BILINEAR)
        img_array = np.asarray(face_resized).astype(np.float32) / 255.0

        img_input = np.expand_dims(img_array, axis=0)
        if wants_grayscale:
            img_input = np.expand_dims(img_input, axis=-1)

        # Thread-safe inference
        with ai_lock:
            emotion_interpreter.set_tensor(
                emotion_input_details[0]['index'],
                img_input
            )
            emotion_interpreter.invoke()
            output_data = emotion_interpreter.get_tensor(
                emotion_output_details[0]['index']
            )[0]

        # Softmax normalization
        exp_x = np.exp(output_data - np.max(output_data))
        output_data = exp_x / exp_x.sum()

        best_idx = np.argmax(output_data)
        label = EMOTION_LABELS[best_idx]

        # Smile confidence comes from "Happy" index (FER+ standard)
        smile_score = float(output_data[1])

        # Sensitivity correction for webcam lighting conditions
        if output_data[1] > 0.40 and label == "Neutral":
            label = "Happy"
            best_idx = 1

        return label, smile_score

    except Exception as e:
        print(f"❌ Emotion Error: {e}")
        return "Neutral", 0.0

# =======================================
# 🔹 FIXED LIVENESS (Scale 4.0 + BGR)
# =======================================


def checkLiveness(image_np, face_box):
    """
    Enhanced Liveness Check with 'Smart Thresholding' to handle smiles/angles.
    """
    print(f"\n🛡️ [checkLiveness] Starting Analysis...")
    
    try:
        # --- 1. QUALITY GATE (Blur Check) ---
        x1, y1, x2, y2 = face_box
        w_box = x2 - x1
        h_box = y2 - y1
        cx, cy = x1 + w_box // 2, y1 + h_box // 2

        face_only = image_np[y1:y2, x1:x2]
        
        if face_only.size == 0: return False

        gray_face = cv2.cvtColor(face_only, cv2.COLOR_BGR2GRAY)
        blur_score = cv2.Laplacian(gray_face, cv2.CV_64F).var()
        print(f"   📉 [Blur Analysis] Score: {blur_score:.2f}")

        # REJECTION LAYER 1: Truly unreadable images
        # We keep this fail-closed because < 40 is useless data.
        if blur_score < 40:
            print(f"   ❌ [FAIL] Image too blurry for analysis.")
            return False

        # --- 2. SMART CROP (Scale 2.7x) ---
        scale = 2.7
        max_side = max(w_box, h_box)
        square_size = int(max_side * scale)

        # --- 3. REFLECT PADDING ---
        h_img, w_img, _ = image_np.shape
        crop_x1 = cx - square_size // 2
        crop_y1 = cy - square_size // 2
        crop_x2 = crop_x1 + square_size
        crop_y2 = crop_y1 + square_size
        
        pad_top = max(0, -crop_y1); pad_bottom = max(0, crop_y2 - h_img)
        pad_left = max(0, -crop_x1); pad_right = max(0, crop_x2 - w_img)

        start_x = max(0, crop_x1); start_y = max(0, crop_y1)
        end_x = min(w_img, crop_x2); end_y = min(h_img, crop_y2)

        if end_x > start_x and end_y > start_y:
            face_region = image_np[start_y:end_y, start_x:end_x]
            padded_crop = cv2.copyMakeBorder(face_region, pad_top, pad_bottom, pad_left, pad_right, cv2.BORDER_REFLECT_101)
        else:
            return False

        # --- 4. MODEL INFERENCE ---
        face_resized = cv2.resize(padded_crop, (80, 80), interpolation=cv2.INTER_LINEAR)
        img_array = face_resized.astype(np.float32)
        
        img_array = img_array[..., ::-1] # BGR -> RGB
        
        # Normalize
        img_array = img_array / 255.0
        mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
        std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
        img_array = (img_array - mean) / std
        
        # Shape Fix
        input_shape = liveness_input_details[0]['shape']
        if input_shape[1] == 3: 
            img_array = np.transpose(img_array, (2, 0, 1))
        
        input_data = np.expand_dims(img_array, axis=0)

        with ai_lock:
            liveness_interpreter.set_tensor(liveness_input_details[0]['index'], input_data)
            liveness_interpreter.invoke()
            output_data = liveness_interpreter.get_tensor(liveness_output_details[0]['index'])[0]

        # --- 5. RESULTS (THE FIX) ---
        exp_vals = np.exp(output_data - np.max(output_data))
        probs = exp_vals / np.sum(exp_vals)
        prob_real = probs[2]

        # ---------------------------------------------------------
        # 🔧 SMART THRESHOLDING (Fixes "Smile Failure")
        # ---------------------------------------------------------
        # Instead of a hard step at 80, we slide the threshold.
        # Blur 40 (Bad)  -> Threshold 0.85 (Strict)
        # Blur 100 (Good)-> Threshold 0.70 (Standard)
        
        # 1. Clamp blur to our working range [40, 100]
        clamped_blur = max(40, min(blur_score, 100))
        
        # 2. Convert to a 0.0-1.0 factor (0=Blurry, 1=Sharp)
        quality_factor = (clamped_blur - 40) / (60) 
        
        # 3. Calculate Threshold: 
        # Start at 0.85, subtract up to 0.15 based on quality
        max_strictness = 0.85
        max_lenience = 0.15
        threshold = max_strictness - (quality_factor * max_lenience)

        is_real = prob_real > threshold

        print(f"   📊 [RESULTS] Score: {prob_real:.4f} vs Thresh: {threshold:.3f}")
        
        if is_real:
            print("   ✅ GENUINE")
            return True
        else:
            # 💡 DEBUGGING AID: Distinguish Spoof vs. Bad Angle
            if prob_real > 0.40:
                # If score is okay (0.4-0.7) but failed threshold, it's likely an angle/glare issue
                print(f"   ⚠️ SUSPICIOUS (Possible Angle/Smile Issue). Score {prob_real:.2f} too low.")
            else:
                # If score is super low (<0.4), it's definitely a screen/paper
                print(f"   ⛔ SPOOF DETECTED")
            return False

    except Exception as e:
        print(f"❌ [checkLiveness] Error: {e}")
        return False