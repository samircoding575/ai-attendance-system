import os
import sqlite3
import numpy as np
import json  # Added to handle the schedule dictionary
from PIL import Image
from ai_utils import detect_faces, get_face_embedding

# =======================================
# 🔹 Paths & Database Setup
# =======================================
DB_PATH = "attendance.db"
KNOWN_FACES_DIR = "known_faces"

# Connect SQLite
conn = sqlite3.connect(DB_PATH)
cursor = conn.cursor()

# 🔹 UPDATED: Added department and schedule columns
cursor.execute("""
CREATE TABLE IF NOT EXISTS employees (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    face_encoding BLOB NOT NULL,
    OwnerId TEXT NOT NULL,
    department TEXT,
    schedule TEXT
)
""")
conn.commit()

# =======================================
# 🔹 Configuration Maps
# =======================================
owner_ids = {
    "samir": "0054J000002u2qSQAQ",
    "daoud": "0054J000001p4aNQAQ",
} 

departments_map = {
    "samir": "Engineering",
    "daoud": "Human Resources",
}

DEFAULT_SCHEDULE = {
    "work_days": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
    "shift_start": "09:00",
    "shift_end": "17:00",
    "is_remote_allowed": False,
    "is_part_time": False,
    "remote_days": []
}

# =======================================
# 🔹 Registration Logic
# =======================================
for employee_name in os.listdir(KNOWN_FACES_DIR):
    employee_folder = os.path.join(KNOWN_FACES_DIR, employee_name)
    if not os.path.isdir(employee_folder):
        continue

    name = employee_name.lower()
    cursor.execute("SELECT 1 FROM employees WHERE name = ?", (name,))
    if cursor.fetchone():
        print(f"ℹ️ {name} already exists, skipping.")
        continue

    owner_id = owner_ids.get(name)
    if not owner_id:
        print(f"⚠️ OwnerId not found for {name}, skipping.")
        continue

    # Get Department & Prepare Schedule JSON
    department = departments_map.get(name, "Unassigned")
    schedule_json = json.dumps(DEFAULT_SCHEDULE)  # Convert dict to string for SQLite

    embeddings_list = []

    for img_filename in os.listdir(employee_folder):
        if not img_filename.lower().endswith((".jpg", ".jpeg", ".png")):
            continue

        img_path = os.path.join(employee_folder, img_filename)

        try:
            img_pil = Image.open(img_path).convert("RGB")
            image_np = np.array(img_pil)

            face_boxes = detect_faces(image_np)
            if not face_boxes:
                continue

            embedding = get_face_embedding(image_np, face_boxes[0])
            if embedding is not None:
                embeddings_list.append(embedding)

        except Exception as e:
            print(f"❌ Error processing {img_filename}: {e}")
            continue

    if not embeddings_list:
        print(f"⚠️ No valid faces for {name}, skipping.")
        continue

    # Process Embeddings
    mean_embedding = np.mean(embeddings_list, axis=0)
    mean_embedding = mean_embedding / np.linalg.norm(mean_embedding)
    encoding_blob = mean_embedding.astype(np.float32).tobytes()

    # 🔹 INSERT: Updated to include department and schedule string
    cursor.execute("""
        INSERT INTO employees (name, face_encoding, OwnerId, department, schedule) 
        VALUES (?, ?, ?, ?, ?)
    """, (name, encoding_blob, owner_id, department, schedule_json))
    
    conn.commit()

    print(f"✅ Registered {name} | Dept: {department} | Schedule: Default")

conn.close()
print("🎯 All employees registered successfully!")