from flask import Flask, request, jsonify  # Import Flask to create backend app, handle HTTP requests, and return JSON responses
from flask_cors import CORS  # Enable Cross-Origin Resource Sharing so React frontend can communicate with Flask backend
import numpy as np  # NumPy library for array manipulation (used for images and face encodings)
import base64  # Base64 encoding/decoding to send image data as strings
import datetime  # Python module to work with dates and times
from simple_salesforce import Salesforce  # Library to connect and interact with Salesforce REST API
import time  # Time utilities for delays, timestamps, and token expiration
import pytz  # Timezone handling library (used to convert timestamps to Beirut time)
import threading  # Python threading module to run background sync tasks
import sqlite3  # <-- replacing pymongo usage with sqlite3
from PIL import Image
from ai_utils import detect_faces, get_face_embedding, process_and_average_faces, get_face_landmarks, detect_emotion,checkLiveness
import io
from com.chaquo.python import Python
import os
import json  # <--- Added for Schedule JSON handling
from datetime import timedelta
from salesforce_mobile_auth import get_salesforce, test_salesforce_online
# ============================================================
# GLOBAL TIMEZONE CONSTANT
# ============================================================

# ======================================
# 🔹 Flask App Setup
# ======================================
app = Flask(__name__)
CORS(app)

# ======================================
# 🔹 Prepare Database Path
# ======================================
try:
    # Get Android context (works only on device)
    context = Python.getPlatform().getApplication()
    db_internal_path = os.path.join(context.getFilesDir().getAbsolutePath(), "attendance.db")

    print(f"📱 Running on Android, using internal DB path: {db_internal_path}")

    # Copy database from assets if it doesn't exist
    if not os.path.exists(db_internal_path):
        print("📦 Copying preloaded database from assets/db/attendance.db ...")
        try:
            with context.getAssets().open("db/attendance.db") as src, open(db_internal_path, "wb") as dst:
                dst.write(src.read())
            print(f"✅ Copied database to writable folder: {db_internal_path}")
        except Exception as e:
            print(f"❌ Failed to copy database from assets: {e}")
    else:
        print(f"✅ Database already exists at: {db_internal_path}")

    db_path = db_internal_path

except Exception as e:
    # Local testing fallback
    print(f"💻 Running locally due to error: {e}")
    local_db_dir = r"C:\Users\HP\Ai_Based_Attendance_System\frontend\android\app\src\main\assets\db"
    db_path = os.path.join(local_db_dir, "attendance.db")

# ======================================
# 🔹 Helper: Database Connection
# ======================================
def get_db_connection():
    """Returns a DB connection with Row factory enabled for easier column access."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn

# ======================================
# 🔹 Connect & Ensure Table Exists (With Migration)
# ======================================
if not os.path.exists(db_path):
    print(f"⚠️ Database not found at {db_path}")
else:
    print(f"✅ Using database: {db_path}")

conn = get_db_connection()
cursor = conn.cursor()

# 1. Create Table (Updated Schema)
cursor.execute("""
CREATE TABLE IF NOT EXISTS employees (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    face_encoding BLOB NOT NULL,
    OwnerId TEXT,
    department TEXT DEFAULT 'Unassigned',
    schedule TEXT
)
""")

# 2. ⚠️ MIGRATION LOGIC: Add columns if they are missing in existing DB
# This prevents crashes on phones that already have the old database version.
cursor.execute("PRAGMA table_info(employees)")
columns_info = cursor.fetchall()
current_columns = [info[1] for info in columns_info]

if "department" not in current_columns:
    print("🔧 Migrating DB: Adding 'department' column...")
    cursor.execute("ALTER TABLE employees ADD COLUMN department TEXT DEFAULT 'Unassigned'")

if "schedule" not in current_columns:
    print("🔧 Migrating DB: Adding 'schedule' column...")
    cursor.execute("ALTER TABLE employees ADD COLUMN schedule TEXT")

conn.commit()
# ==========================================================
# 🛑 REPLACE YOUR EXISTING ATTENDANCE_LOGS SETUP WITH THIS
# ==========================================================

# 3. Ensure 'attendance_logs' Table Exists (Updated Schema)
cursor.execute("""
CREATE TABLE IF NOT EXISTS attendance_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_name TEXT,
    timestamp TEXT,
    check_in TEXT,
    break_in TEXT,
    break_out TEXT,
    check_out TEXT,
    OwnerId TEXT,
    status TEXT,
    sync_status TEXT DEFAULT 'pending',
    is_edited BOOLEAN DEFAULT 0
)
""")

# 4. 🔧 MIGRATION LOGIC: Add missing columns to 'attendance_logs'
# This fixes the "no such column" error on devices with old DBs
cursor.execute("PRAGMA table_info(attendance_logs)")
logs_columns_info = cursor.fetchall()
current_logs_columns = [info[1] for info in logs_columns_info]

# ✅ Fix 1: Add 'status' column if missing
if "status" not in current_logs_columns:
    print("🔧 Migrating DB: Adding 'status' column to attendance_logs...")
    cursor.execute("ALTER TABLE attendance_logs ADD COLUMN status TEXT")

# ✅ Fix 2: Add 'is_edited' column if missing
if "is_edited" not in current_logs_columns:
    print("🔧 Migrating DB: Adding 'is_edited' column to attendance_logs...")
    cursor.execute("ALTER TABLE attendance_logs ADD COLUMN is_edited BOOLEAN DEFAULT 0")

conn.commit()

# ==========================================================
# 🔼 END OF UPDATED BLOCK
# ==========================================================

# ======================================
# 🔹 Load Known Faces (Chaquopy-safe)
# ======================================
known_face_encodings = []
known_face_names = []
known_face_owner_ids = []

cursor.execute("SELECT name, face_encoding, OwnerId FROM employees")
rows = cursor.fetchall()
print(f"🔹 Found {len(rows)} rows in employees table")

for idx, row in enumerate(rows, start=1):
    name, encoding_blob, owner_id = row['name'], row['face_encoding'], row['OwnerId']
    try:
        # Load embedding from BLOB
        encoding = np.frombuffer(encoding_blob, dtype=np.float32)

        # Log shape and first 5 values for quick debug
        print(f"📝 [{idx}] Loaded embedding for '{name}' (OwnerId: {owner_id}), shape={encoding.shape}, first 5 values={encoding[:5]}")

        # Append to lists
        known_face_encodings.append(encoding)
        known_face_names.append(name)
        known_face_owner_ids.append(owner_id)

    except Exception as e:
        print(f"⚠️ Failed to load encoding for '{name}': {e}")
        continue

# Final report
print(f"✅ Successfully loaded {len(known_face_encodings)} known faces from SQLite.")
conn.close()

# ============================================================
# 🔄 GLOBALS — Sync Thread Tracking
# ============================================================
sync_thread_started = False   # Background sync thread flag
sf = None                     # Salesforce connection object
desktop_server_url = None     # (Optional if you still use desktop discovery)

# ============================================================
# 🔐 INITIALIZE SALESFORCE CONNECTION (Mobile JWT)
# ============================================================
def init_salesforce_connection():
    global sf
    if sf is None:
        print("[SF-CONNECT] Initializing Salesforce mobile connection...")
        try:
            
            if test_salesforce_online():
                sf = get_salesforce()
                print("🟢 Salesforce connection established.")
            else:
                print("🔴 Salesforce is offline — running in local-only mode.")
                sf = None
        except Exception as e:
            print(f"❌ Failed initializing Salesforce: {e}")
            sf = None
BEIRUT_TZ = pytz.timezone("Asia/Beirut")




def sync_pending_logs():
  global sync_thread_started, sf
  print("🔁 [SYNC] Background Salesforce sync thread started.")

  while True:
    try:
      if sf is None:
        init_salesforce_connection()

      # Android DB path
      try:
        context = Python.getPlatform().getApplication()
        db_path = os.path.join(
          context.getFilesDir().getAbsolutePath(),
          "attendance.db"
        )
      except:
        db_path = "attendance.db"

      conn = sqlite3.connect(db_path, check_same_thread=False)
      cursor = conn.cursor()

      # Fetch ALL fields required for Salesforce syncing
      cursor.execute("""
        SELECT
          id, employee_name, OwnerId, action, timestamp,
          check_in, check_out, break_in, break_out
        FROM attendance_logs
        WHERE sync_status='pending'
      """)

      pending_logs = cursor.fetchall()

      if not pending_logs or sf is None:
        conn.close()
        time.sleep(60)
        continue

      for log in pending_logs:
        (
          log_id, emp_name, owner_id, action, ts_str,
          check_in, check_out, break_in, break_out
        ) = log

        try:
          # Parse timestamp
          try:
            dt_obj = datetime.datetime.fromisoformat(ts_str)
          except:
            dt_obj = datetime.datetime.now()

          # PERFORM SYNC with ALL time fields
          perform_salesforce_sync(
            owner_id=owner_id,
            employee_name=emp_name,
            action=action,
            timestamp_dt=dt_obj,
            check_in=check_in,
            check_out=check_out,
            break_in=break_in,
            break_out=break_out
          )

          # Mark record as synced
          cursor.execute("""
            UPDATE attendance_logs
            SET sync_status='synced',
              last_sync_attempt=?
            WHERE id=?
          """, (datetime.datetime.now().isoformat(), log_id))
          conn.commit()

          print(f"[SF SYNC] ✅ Background sync successful for {emp_name}")

        except Exception as e:
          print(f"[SF SYNC] ⚠️ Sync failed for {emp_name}: {e}")

          cursor.execute("""
            UPDATE attendance_logs
            SET last_sync_attempt=?
            WHERE id=?
          """, (datetime.datetime.now().isoformat(), log_id))
          conn.commit()

      conn.close()
      time.sleep(60)

    except Exception as e:
      print(f"[SF SYNC] ❌ Critical sync loop error: {e}")
      time.sleep(60)

# ============================================================
# 🔧 Convert ISO Timestamp → Salesforce TIME Format (HH:MM:SS.000Z)
# ============================================================
def convert_to_salesforce_time(iso_ts):
    """
    Converts an ISO datetime string into Salesforce time type:
    -> 'HH:MM:SS.000Z' (Beirut Time)
    """
    if not iso_ts:
        return None

    try:
        #dt = datetime.datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        dt = datetime.datetime.fromisoformat(iso_ts)
    except:
        return None

    beirut = pytz.timezone("Asia/Beirut")
    dt_brt = dt.astimezone(beirut)

    return dt_brt.strftime("%H:%M:%S.000Z")


def perform_salesforce_sync(
  owner_id, employee_name, action, timestamp_dt,
  check_in=None, check_out=None, break_in=None, break_out=None
):
  """
  Syncs attendance logs to Salesforce.
  Salesforce fields are TIME type — only HH:MM:SS.000Z is sent.
  """

  if sf is None:
    raise Exception("Salesforce not connected")

  # Convert timestamp to Beirut (date only)
  beirut = pytz.timezone("Asia/Beirut")
  if timestamp_dt.tzinfo is None:
    timestamp_dt = pytz.utc.localize(timestamp_dt)
  ts_beirut = timestamp_dt.astimezone(beirut)

  date_str = ts_beirut.date().isoformat()

  print(f"[SF SYNC] Preparing sync for {employee_name} on {date_str}")

  # Query Salesforce for existing record
  query = f"""
    SELECT Id, Check_In__c, Check_Out__c, break_in__c, break_out__c
    FROM Daily_Report__c
    WHERE OwnerId = '{owner_id}' AND Date__c = {date_str}
    LIMIT 1
  """

  results = sf.query(query)
  total = results.get("totalSize", 0)

  # ============================================================
  # UPDATE EXISTING RECORD
  # ============================================================
  if total > 0:
    record = results["records"][0]
    rec_id = record["Id"]

    update_data = {}

    # Update fields ONLY if they exist locally and NOT in Salesforce
    if check_in and not record.get("Check_In__c"):
      update_data["Check_In__c"] = convert_to_salesforce_time(check_in)

    if check_out and not record.get("Check_Out__c"):
      update_data["Check_Out__c"] = convert_to_salesforce_time(check_out)

    if break_in and not record.get("break_in__c"):
      update_data["break_in__c"] = convert_to_salesforce_time(break_in)

    if break_out and not record.get("break_out__c"):
      update_data["break_out__c"] = convert_to_salesforce_time(break_out)

    if update_data:
      sf.Daily_Report__c.update(rec_id, update_data)
      print(f"[SF SYNC] 🔄 Updated Salesforce record {rec_id} with {update_data}")
      return "updated"

    return "no_change"


  # ============================================================
  # CREATE NEW SALESFORCE RECORD (FULLY FILLED)
  # ============================================================
  new_record = {
    "OwnerId": owner_id,
    "Date__c": date_str,
    "Name": employee_name,

    # ALWAYS include available fields (no dependence on action)
    "Check_In__c": convert_to_salesforce_time(check_in),
    "Check_Out__c": convert_to_salesforce_time(check_out),
    "break_in__c": convert_to_salesforce_time(break_in),
    "break_out__c": convert_to_salesforce_time(break_out),
  }

  print(f"[SF SYNC] 🆕 Creating new Salesforce Daily_Report__c: {new_record}")
  sf.Daily_Report__c.create(new_record)

  return "created"

# ============================================================
# 🔥 ROUTE HANDLER
# ============================================================


@app.route('/<action>', methods=['POST'])
def handle_action(action):
    # Security check to ensure only valid actions are processed
    valid_actions = ["checkin", "checkout", "breakin", "breakout", "auto", "switch_remote"]
    
    if action in valid_actions:
        return process_face(action)
    
    # If it's the live feed, handle it separately (if your live logic is different)
    if action == "live_feed":
        # Call your specific live feed function if it's different, 
        # or separate it if it doesn't fit the process_face logic.
        return process_live_feed() 

    return jsonify({"status": "error", "message": "Invalid Endpoint"}), 404

def process_face(action):
    # ------------------------------------------------------
    # Global resources:
    # sync_thread_started : Ensures background sync thread is started only once
    # sf                  : Salesforce connection handle
    # ------------------------------------------------------
    global sync_thread_started, sf

    # Ensure Salesforce connection is initialized
    if sf is None:
        init_salesforce_connection()

    # Debug logging for traceability
    print("\n===============================")
    print(f"[PROCESS_FACE] Action: {action}")
    print("===============================")

    try:
        # ==================================================
        # 1. IMAGE DECODING
        # ==================================================
        # Extract base64 image data sent from the frontend
        # Convert it into a NumPy RGB array usable by CV models
        data = request.get_json()
        image_data = data.get("image", "").split(",")[1]
        rgb_frame = np.array(
            Image.open(io.BytesIO(base64.b64decode(image_data))).convert("RGB"),
            dtype=np.uint8
        )

        # ==================================================
        # 2. FACE DETECTION
        # ==================================================
        # Detect face bounding boxes from the image
        boxes = detect_faces(rgb_frame)
        if not boxes:
            # Auto mode returns a soft response (no error)
            if action == "auto":
                 return jsonify({"status": "no_face", "message": "No face detected"}), 200
            # Manual actions treat missing face as an error
            return jsonify({"status": "error", "message": "No face detected"}), 400
        
        # Use the first detected face only
        face_box = boxes[0]

        # ==================================================
        # 3. FACE EMBEDDING & MATCHING
        # ==================================================
        # Generate face embedding (numerical representation)
        face_embedding = get_face_embedding(rgb_frame, face_box)
        if face_embedding is None:
             return jsonify({"status": "error", "message": "Embedding failed"}), 400
        
        # Normalize embedding vector to unit length
        face_norm = face_embedding / (np.linalg.norm(face_embedding) + 1e-10)
        MATCH_THRESHOLD = 0.75  

        # Initialize matching state
        name = "Unknown"
        owner_id = None
        min_dist = 999
        best_i = None

        # Debug logging for face recognition
        print("\n🔍 --- RECOGNITION DEBUG LOGS ---")
        for i, known_enc in enumerate(known_face_encodings):
            enc_norm = known_enc / (np.linalg.norm(known_enc) + 1e-10)
            dist = np.linalg.norm(face_norm - enc_norm)
            
            # Print close comparisons for debugging
            if dist < 1.1: 
                print(f"   -> Compare vs {known_face_names[i]}: {dist:.4f}")

            # Track closest match
            if dist < min_dist:
                min_dist = dist
                best_i = i

        print(f"   👉 BEST MATCH: {known_face_names[best_i] if best_i is not None else 'None'} with Dist: {min_dist:.4f}")
        print("----------------------------------\n")

        # Reject if no match meets the threshold
        if best_i is None or min_dist > MATCH_THRESHOLD:
            print(f"❌ ACCESS DENIED: Best match {min_dist:.4f} is above threshold {MATCH_THRESHOLD}")
            return jsonify({
                "status": "error", 
                "message": "Face not recognized (Access Denied)",
                "debug_dist": f"{min_dist:.4f}" 
            }), 401

        # Successful recognition
        name = known_face_names[best_i]
        owner_id = known_face_owner_ids[best_i]
        print(f"✅ ACCESS GRANTED: {name}")

        # ==================================================
        # 4. TIME INITIALIZATION
        # ==================================================
        # All timestamps are handled in Beirut timezone
        timestamp_beirut = datetime.datetime.now(BEIRUT_TZ)
        today_str = timestamp_beirut.strftime("%Y-%m-%d")
        current_time_iso = timestamp_beirut.isoformat()

        # ==================================================
        # 5. SQLITE DATABASE CONNECTION
        # ==================================================
        # Attempt Android internal storage path first (Chaquopy)
        try:
            context = Python.getPlatform().getApplication()
            DB_PATH = os.path.join(context.getFilesDir().getAbsolutePath(), "attendance.db")
        except:
            # Fallback for desktop/testing environments
            DB_PATH = "attendance.db"
        
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row 
        cursor = conn.cursor()

        # Ensure attendance table exists
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS attendance_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                employee_name TEXT, OwnerId TEXT, action TEXT, timestamp TEXT,
                sync_status TEXT DEFAULT 'pending', last_sync_attempt TEXT, sf_record_id TEXT
            )
        """)

        # Schema migration checks (safe additive migrations)
        cursor.execute("PRAGMA table_info(attendance_logs)")
        cols = [info[1] for info in cursor.fetchall()]
        if "break_in" not in cols: cursor.execute("ALTER TABLE attendance_logs ADD COLUMN break_in TEXT")
        if "break_out" not in cols: cursor.execute("ALTER TABLE attendance_logs ADD COLUMN break_out TEXT")
        if "check_out" not in cols: cursor.execute("ALTER TABLE attendance_logs ADD COLUMN check_out TEXT")
        if "check_in" not in cols: cursor.execute("ALTER TABLE attendance_logs ADD COLUMN check_in TEXT")
        conn.commit()

        # ==================================================
        # 6. FETCH TODAY'S RECORD
        # ==================================================
        cursor.execute("""
            SELECT id, action, timestamp, break_in, break_out, check_out, check_in
            FROM attendance_logs 
            WHERE employee_name = ? AND timestamp LIKE ?
            ORDER BY id DESC LIMIT 1
        """, (name, f"{today_str}%"))
        
        existing_record = cursor.fetchone()
        log_id = None
        
        # ==================================================
        # 🛡️ LIVENESS DETECTION SECURITY CHECK
        # ==================================================
        # We verify liveness AFTER identifying the user but BEFORE any DB writes.
        # This ensures spoofed records are caught, logged, but NOT synced.
        
        is_live = checkLiveness(rgb_frame, face_box)

        if not is_live:
            print(f"⚠️ [SPOOF DETECTED] User: {name} | Action: {action} blocked.")
            
            # 1. Log the Spoof Attempt Locally
            # We set 'action' to 'spoofed' and 'sync_status' to 'failed' to prevent syncing.
            cursor.execute("""
                INSERT INTO attendance_logs (employee_name, OwnerId, action, timestamp, check_in, sync_status)
                VALUES (?, ?, 'spoofed', ?, 'Spoofed', 'failed')
            """, (name, owner_id, current_time_iso))
            conn.commit()
            
            # 2. Return Alert to Frontend immediately (Blocking execution)
            conn.close()
            return jsonify({
                "status": "spoofed",
                "name": name,
                "action": action,
                "message": "⚠️ Spoofing Detected! Access Denied."
            }), 403

        # ==================================================
        # 7. ACTION-SPECIFIC BUSINESS LOGIC
        # ==================================================
        
        if action == "checkin":
            # Prevent multiple check-ins in one day
            if existing_record and existing_record["check_in"]:
                conn.close()
                return jsonify({"status": "already_done", "name": name, "action": "checkin", "message": "You already checked in today."})
            
            cursor.execute("""
                INSERT INTO attendance_logs (employee_name, OwnerId, action, timestamp, check_in, sync_status)
                VALUES (?, ?, 'checkin', ?, ?, 'pending')
            """, (name, owner_id, current_time_iso, current_time_iso))
            conn.commit()
            log_id = cursor.lastrowid

        elif action == "breakin":
            # Break can only start after check-in
            if not existing_record:
                conn.close()
                return jsonify({"status": "error", "name": name, "message": "You must Check In first!"})
            
            if existing_record["check_out"]:
                conn.close()
                return jsonify({"status": "error", "name": name, "message": "You cannot take a break after checking out."})
            
            if existing_record["break_in"]:
                conn.close()
                return jsonify({"status": "already_done", "name": name, "action": "breakin", "message": "You already started your break."})
            
            log_id = existing_record["id"]
            cursor.execute(
                "UPDATE attendance_logs SET break_in=?, sync_status='pending' WHERE id=?",
                (current_time_iso, log_id)
            )
            conn.commit()

        elif action == "breakout":
            if not existing_record:
                conn.close()
                return jsonify({"status": "error", "name": name, "message": "You must Check In first!"})
            if not existing_record["break_in"]:
                 conn.close()
                 return jsonify({"status": "error", "name": name, "message": "You haven't started a break yet!"})
            if existing_record["break_out"]:
                conn.close()
                return jsonify({"status": "already_done", "name": name, "action": "breakout", "message": "You already ended your break."})
            
            log_id = existing_record["id"]
            cursor.execute(
                "UPDATE attendance_logs SET break_out=?, sync_status='pending' WHERE id=?",
                (current_time_iso, log_id)
            )
            conn.commit()

        elif action == "switch_remote":
            # Remote mode transition requires an existing check-in
            if not existing_record:
                conn.close()
                return jsonify({"status": "error", "name": name, "message": "You must Check In first!"})
            
            if existing_record["check_out"]:
                conn.close()
                return jsonify({"status": "already_done", "name": name, "action": "switch_remote", "message": "You already checked out."})
            
            log_id = existing_record["id"]

            # Auto-close break if active
            if existing_record["break_in"] and not existing_record["break_out"]:
                print(f"ℹ️ [REMOTE] User {name} switching to remote during break. Closing break at {current_time_iso}")
                cursor.execute(
                    "UPDATE attendance_logs SET break_out=? WHERE id=?",
                    (current_time_iso, log_id)
                )

            # Attempt schedule-based checkout calculation
            cursor.execute("SELECT schedule FROM employees WHERE name = ?", (name,))
            emp_data = cursor.fetchone()
            
            final_checkout_iso = None 

            if emp_data and emp_data["schedule"]:
                try:
                    import json
                    schedule = json.loads(emp_data["schedule"])
                    day_name = timestamp_beirut.strftime("%A")
                    day_config = schedule.get("weekly", {}).get(day_name, {})
                    
                    if day_config.get("active"):
                        end_time_str = day_config.get("end", "17:00")
                        today_date = timestamp_beirut.strftime("%Y-%m-%d")
                        expected_dt_str = f"{today_date}T{end_time_str}:00"
                        final_checkout_iso = expected_dt_str if expected_dt_str > current_time_iso else current_time_iso
                except:
                    pass

            # Fallback: default shift length
            if not final_checkout_iso:
                check_in_time = existing_record["check_in"]
                try:
                    dt_in = datetime.datetime.fromisoformat(check_in_time)
                    dt_out = dt_in + datetime.timedelta(hours=9)
                    final_checkout_iso = dt_out.isoformat()
                except:
                    final_checkout_iso = current_time_iso

            cursor.execute(
                "UPDATE attendance_logs SET action='remote_handoff', check_out=?, sync_status='pending' WHERE id=?",
                (final_checkout_iso, log_id)
            )
            conn.commit()

        elif action == "checkout":
            if not existing_record:
                conn.close()
                return jsonify({"status": "error", "name": name, "message": "You must Check In first!"})
            if existing_record["check_out"]:
                conn.close()
                return jsonify({"status": "already_done", "name": name, "action": "checkout", "message": "You already checked out."})
            
            log_id = existing_record["id"]

            # Auto-close break if needed
            if existing_record["break_in"] and not existing_record["break_out"]:
                cursor.execute(
                    "UPDATE attendance_logs SET break_out=? WHERE id=?",
                    (current_time_iso, log_id)
                )
            
            cursor.execute(
                "UPDATE attendance_logs SET check_out=?, sync_status='pending' WHERE id=?",
                (current_time_iso, log_id)
            )
            conn.commit()

        elif action == "auto":
            # Automatic check-in / check-out logic with cooldown protection
            DEBOUNCE_SECONDS = 8
            MINIMUM_GAP_SECONDS = 100

            if not existing_record:
                cursor.execute("""
                    INSERT INTO attendance_logs (employee_name, OwnerId, action, timestamp, check_in, sync_status)
                    VALUES (?, ?, 'checkin', ?, ?, 'pending')
                """, (name, owner_id, current_time_iso, current_time_iso))
                conn.commit()
                log_id = cursor.lastrowid
                action = "checkin"
            else:
                if not existing_record["check_out"]:
                    last_ts_str = existing_record["check_in"]
                    try:
                        clean_ts = last_ts_str.replace(" ", "T")
                        last_log_time = datetime.datetime.fromisoformat(clean_ts)
                        if last_log_time.tzinfo is None and timestamp_beirut.tzinfo is not None:
                             last_log_time = last_log_time.replace(tzinfo=timestamp_beirut.tzinfo)
                    except:
                        last_log_time = timestamp_beirut - datetime.timedelta(days=1)
                    
                    time_diff = (timestamp_beirut - last_log_time).total_seconds()

                    if time_diff < DEBOUNCE_SECONDS:
                        rem = int(DEBOUNCE_SECONDS - time_diff)
                        conn.close()
                        return jsonify({"status": "cooldown_wait", "name": name, "action": "wait", "message": f"Wait {rem}s."})
                    
                    if time_diff < MINIMUM_GAP_SECONDS:
                        rem = int(MINIMUM_GAP_SECONDS - time_diff)
                        conn.close()
                        return jsonify({
                            "status": "cooldown_wait",
                            "name": name,
                            "action": "wait",
                            "cooldown_remaining": rem,
                            "message": f"Wait {int(rem/60)}m {rem%60}s before checking out."
                        })
                    
                    # Auto-close break if open
                    if existing_record["break_in"] and not existing_record["break_out"]:
                        cursor.execute(
                            "UPDATE attendance_logs SET break_out=? WHERE id=?",
                            (current_time_iso, existing_record["id"])
                        )
                    
                    cursor.execute(
                        "UPDATE attendance_logs SET check_out=?, sync_status='pending' WHERE id=?",
                        (current_time_iso, existing_record["id"])
                    )
                    conn.commit()
                    log_id = existing_record["id"]
                    action = "checkout"
                else:
                    conn.close()
                    return jsonify({"status": "already_done", "name": name, "action": "checkout", "message": "You already checked out today."})

        # ==================================================
        # 8. SALESFORCE SYNC
        # ==================================================
        backend_status = "offline"
        msg_map = {
            "checkin": "Welcome!",
            "checkout": "Goodbye!",
            "breakin": "Enjoy your break!",
            "breakout": "Welcome back!",
            "switch_remote": "Remote Mode Activated"
        }
        
        if action == "switch_remote" and 'final_checkout_iso' in locals():
            time_only = final_checkout_iso.split("T")[1][:5]
            message = f"Remote Mode. Auto-Checkout: {time_only}"
        else:
            message = msg_map.get(action, "Action Recorded")

        if sf and log_id:
            try:
                cursor.execute("SELECT * FROM attendance_logs WHERE id = ?", (log_id,))
                fresh_record = cursor.fetchone()

                res_type = perform_salesforce_sync(
                    owner_id=owner_id,
                    employee_name=name,
                    action=action,
                    timestamp_dt=timestamp_beirut,
                    check_in=fresh_record["check_in"],
                    check_out=fresh_record["check_out"],
                    break_in=fresh_record["break_in"],
                    break_out=fresh_record["break_out"]
                )

                cursor.execute(
                    "UPDATE attendance_logs SET sync_status='synced', last_sync_attempt=? WHERE id=?",
                    (datetime.datetime.now(BEIRUT_TZ).isoformat(), log_id)
                )
                conn.commit()
                backend_status = "synced"
                print(f"[IMMEDIATE SYNC] Success ({res_type})")

            except Exception as e:
                print(f"[IMMEDIATE SYNC] Failed: {e}")
                if not sync_thread_started:
                    threading.Thread(target=sync_pending_logs, daemon=True).start()
                    sync_thread_started = True
        else:
            if not sync_thread_started:
                threading.Thread(target=sync_pending_logs, daemon=True).start()
                sync_thread_started = True

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"status": "error", "message": str(e)}), 500
    
    finally:
        if 'conn' in locals():
            conn.close()

    # ==================================================
    # FINAL RESPONSE
    # ==================================================
    return jsonify({
        "status": backend_status,
        "name": name,
        "action": action,
        "message": message
    })
# ============================================================
# 🚨 GET SPOOFED LOGS (Must include l.id)
# ============================================================
@app.route("/get_spoofed_logs", methods=["GET"])
def get_spoofed_logs():
    try:
        # Get today's date in Beirut
        today_beirut = datetime.datetime.now(BEIRUT_TZ).date()
        today_str = today_beirut.strftime("%Y-%m-%d")

        conn = get_db_connection()
        cursor = conn.cursor()

        # ✅ CRITICAL FIX: Make sure 'l.id' is the first thing selected
        query = f"""
            SELECT l.id, l.employee_name, l.timestamp, l.status, l.action
            FROM attendance_logs l
            WHERE l.action = 'spoofed' 
            AND l.timestamp LIKE '{today_str}%'
            ORDER BY l.id DESC
        """
        cursor.execute(query)
        rows = cursor.fetchall()
        conn.close()

        logs = []
        for row in rows:
            logs.append({
                "id": row["id"],  # <--- This was likely missing or None
                "employee_name": row["employee_name"],
                "timestamp": row["timestamp"],
                "status": row["status"],
                "action": row["action"] if "action" in row.keys() else "Unknown"
            })

        return jsonify({"status": "success", "logs": logs})

    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500       
# ============================================================
# 🗑️ DELETE SINGLE LOG (Fix for "Coming Back")
# ============================================================
@app.route("/attendanceNotif/<int:log_id>", methods=["DELETE"])
def delete_logNotif(log_id):
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Check if record exists
        cursor.execute("SELECT id FROM attendance_logs WHERE id = ?", (log_id,))
        if not cursor.fetchone():
            conn.close()
            return jsonify({"status": "error", "message": "Record not found"}), 404

        # actually delete it
        cursor.execute("DELETE FROM attendance_logs WHERE id = ?", (log_id,))
        conn.commit()
        conn.close()

        print(f"[DELETE] 🗑️ Successfully deleted log ID {log_id}")
        return jsonify({"status": "success", "message": "Deleted"}), 200

    except Exception as e:
        print(f"[DELETE] ❌ Error: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500


# ============================================================
# 🧹 CLEAR ALL SPOOFS (Fix for "Clear All" not working)
# ============================================================
@app.route("/attendance/spoof/all", methods=["DELETE"])
def delete_all_spoofs():
    try:
        # Get today's date string to only delete TODAY's spoofs
        today_str = datetime.datetime.now(BEIRUT_TZ).strftime("%Y-%m-%d")
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Delete only records marked as 'spoofed' for today
        cursor.execute(f"DELETE FROM attendance_logs WHERE action = 'spoofed' AND timestamp LIKE '{today_str}%'")
        conn.commit()
        deleted_count = cursor.rowcount
        conn.close()
        
        print(f"[SPOOF] 🧹 Cleared {deleted_count} spoofing alerts.")
        return jsonify({"status": "success", "message": f"Cleared {deleted_count} alerts"}), 200

    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500        

# ======================================
# 🔹 Get Today's Detailed Attendance Endpoint
# ======================================
@app.route("/attendance/today", methods=["GET"])
def get_today_attendance():
    try:
        print("[TODAY] Step 1: Determining today's date in Beirut timezone...")
        today_beirut = datetime.datetime.now(BEIRUT_TZ).date()
        today_str = today_beirut.strftime("%Y-%m-%d")

        conn = get_db_connection()
        cursor = conn.cursor()

        # 1. Fetch Logs (Modified Query)
        # ✅ CHANGE 1: Added 'l.is_edited' to SELECT
        # ✅ CHANGE 2: Added 'AND l.status != "spoofed"' to WHERE to hide spoofs
        query = f"""
            SELECT 
                l.id, l.employee_name, l.check_in, l.break_in, l.break_out, l.check_out,
                l.is_edited, 
                e.department
            FROM attendance_logs l
            LEFT JOIN employees e ON l.employee_name = e.name
            WHERE l.timestamp LIKE '{today_str}%' 
            AND (l.action IS NULL OR l.action != 'spoofed')
            ORDER BY l.id DESC
        """
        cursor.execute(query)
        rows = cursor.fetchall()
        conn.close()

        # 2. Format Data
        logs = []
        for row in rows:
            # (Keep your existing fmt_time helper here)
            def fmt_time(iso_str):
                if not iso_str: return None
                try:
                    if iso_str.endswith("Z"):
                        dt = datetime.datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
                    else:
                        dt = datetime.datetime.fromisoformat(iso_str)
                    return dt.astimezone(BEIRUT_TZ).isoformat()
                except:
                    return None

            logs.append({
                "id": row["id"],
                "name": row["employee_name"],
                "department": row["department"] or "Unassigned",
                "check_in": fmt_time(row["check_in"]),
                "break_in": fmt_time(row["break_in"]),
                "break_out": fmt_time(row["break_out"]),
                "check_out": fmt_time(row["check_out"]),
                "is_edited": bool(row["is_edited"]) if "is_edited" in row.keys() else False # ✅ Pass to Frontend
            })

        return jsonify({
            "status": "success",
            "logs": logs
        })

    except Exception as e:
        print(f"[TODAY] ❌ Error: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500


# ============================================================
# ✏️ UPDATE LOG ENDPOINT (Strict Online + Time Fix)
# ============================================================
@app.route("/attendance/<int:log_id>", methods=["PUT"])
def update_log(log_id):
    global sf 

    if sf is None:
        init_salesforce_connection()
    if sf is None:
        return jsonify({"status": "error", "message": "Salesforce unreachable."}), 503

    try:
        data = request.json
        # ... (Keep existing data extraction logic) ...
        check_in = data.get("check_in")
        break_in = data.get("break_in")
        break_out = data.get("break_out")
        check_out = data.get("check_out")

        conn = get_db_connection()
        cursor = conn.cursor()

        # ... (Keep existing logic to fetch OwnerId/Record) ...
        cursor.execute("SELECT OwnerId, timestamp FROM attendance_logs WHERE id = ?", (log_id,))
        record = cursor.fetchone()
        
        if not record:
            conn.close()
            return jsonify({"status": "error", "message": "Record not found"}), 404

        owner_id = record["OwnerId"]

        # ... (Keep existing Salesforce Update Logic) ...
        # (Assuming the SF update part remains identical to your code)

        # 4. Update SQLite (Modified)
        # ✅ CHANGE: Set 'is_edited = 1'
        cursor.execute("""
            UPDATE attendance_logs 
            SET check_in = ?, break_in = ?, break_out = ?, check_out = ?, 
                sync_status = 'synced', is_edited = 1
            WHERE id = ?
        """, (check_in, break_in, break_out, check_out, log_id))
        
        conn.commit()
        conn.close()

        return jsonify({"status": "success", "message": "Record updated"}), 200

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"status": "error", "message": str(e)}), 500
#@app.route("/attendance/today", methods=["GET"])
def get_today_attendances():
    try:
        print("[TODAY] Step 1: Determining today's date in Beirut timezone...")
        today_beirut = datetime.datetime.now(BEIRUT_TZ).date()
        today_str = today_beirut.strftime("%Y-%m-%d") # String match is safer for our partial timestamps

        # Connect DB
        conn = get_db_connection() # Use helper for row_factory
        cursor = conn.cursor()

        # 1. Fetch Logs + Join with Employees to get Department
        # We assume employee_name in logs matches name in employees table
        query = f"""
            SELECT 
                l.id, l.employee_name, l.check_in, l.break_in, l.break_out, l.check_out,
                e.department
            FROM attendance_logs l
            LEFT JOIN employees e ON l.employee_name = e.name
            WHERE l.timestamp LIKE '{today_str}%'
            ORDER BY l.id DESC
        """
        cursor.execute(query)
        rows = cursor.fetchall()
        conn.close()

        # 2. Format Data
        logs = []
        for row in rows:
            # Helper to format ISO string to Time (HH:MM)
            def fmt_time(iso_str):
                if not iso_str: return None
                try:
                    # Handle Z if present
                    if iso_str.endswith("Z"):
                        dt = datetime.datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
                    else:
                        dt = datetime.datetime.fromisoformat(iso_str)
                    return dt.astimezone(BEIRUT_TZ).isoformat()
                except:
                    return None

            logs.append({
                "id": row["id"],
                "name": row["employee_name"],
                "department": row["department"] or "Unassigned",
                "check_in": fmt_time(row["check_in"]),
                "break_in": fmt_time(row["break_in"]),
                "break_out": fmt_time(row["break_out"]),
                "check_out": fmt_time(row["check_out"]),
            })

        return jsonify({
            "status": "success",
            "logs": logs
        })

    except Exception as e:
        print(f"[TODAY] ❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"status": "error", "message": str(e)}), 500
    
# ============================================================
# 🗑️ DELETE LOG ENDPOINT (Syncs to SF)
# ============================================================
@app.route("/attendance/<int:log_id>", methods=["DELETE"])
def delete_log(log_id):
    global sf  # Ensure we are referencing the global variable

    try:
        # 🟢 FIX: Try to connect if not already connected
        if sf is None:
            init_salesforce_connection()

        # 1. BLOCKING CHECK: Ensure Salesforce/Internet is available
        if sf is None:
            return jsonify({"status": "error", "message": "No internet connection or Salesforce unreachable. Action blocked."}), 503

        conn = get_db_connection()
        cursor = conn.cursor()
        
        # 2. Fetch info for SF lookup
        cursor.execute("SELECT employee_name, OwnerId, timestamp FROM attendance_logs WHERE id = ?", (log_id,))
        record = cursor.fetchone()
        
        if not record:
            conn.close()
            return jsonify({"status": "error", "message": "Record not found"}), 404

        owner_id = record["OwnerId"]
        ts_str = record["timestamp"]
        
        # Format Date for SOQL
        try:
            date_obj = datetime.datetime.fromisoformat(ts_str).date()
            date_str = date_obj.isoformat() # Format: YYYY-MM-DD
        except:
            date_str = datetime.datetime.now().strftime("%Y-%m-%d")

        # 3. Salesforce Action (Performed BEFORE Local Delete)
        try:
            query = f"SELECT Id FROM Daily_Report__c WHERE OwnerId = '{owner_id}' AND Date__c = {date_str} LIMIT 1"
            res = sf.query(query)
            if res["totalSize"] > 0:
                sf_id = res["records"][0]["Id"]
                sf.Daily_Report__c.delete(sf_id)
                print(f"[DELETE] ✅ Deleted Salesforce record {sf_id}")
            else:
                print("[DELETE] ⚠️ No matching Salesforce record found. Proceeding with local delete.")
        except Exception as e:
            # CRITICAL: If SF fails, we BLOCK the local delete
            conn.close()
            print(f"[DELETE] ❌ Salesforce Sync Failed: {e}")
            return jsonify({"status": "error", "message": f"Salesforce unreachable: {str(e)}"}), 503

        # 4. Delete from SQLite (Only reaches here if SF succeeded or SF record was missing but connection worked)
        cursor.execute("DELETE FROM attendance_logs WHERE id = ?", (log_id,))
        conn.commit()
        conn.close()
        print(f"[DELETE] Removed local record ID {log_id}")
        
        return jsonify({"status": "success", "message": "Record deleted successfully"}), 200

    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


# ============================================================
# ✏️ UPDATE LOG ENDPOINT (Strict Online + Time Fix)
# ============================================================

def update_logs(log_id):
    global sf # Ensure we are referencing the global variable

    # 🟢 FIX: Try to connect if not already connected
    if sf is None:
        init_salesforce_connection()

    # 🛑 BLOCK IF OFFLINE: Check Salesforce connection immediately
    if sf is None:
        return jsonify({
            "status": "error", 
            "message": "Salesforce cannot be reached. Please check your internet connection."
        }), 503

    try:
        data = request.json
        check_in = data.get("check_in")
        break_in = data.get("break_in")
        break_out = data.get("break_out")
        check_out = data.get("check_out")

        conn = get_db_connection()
        cursor = conn.cursor()

        # 1. Fetch original record for OwnerId & Date
        cursor.execute("SELECT OwnerId, timestamp FROM attendance_logs WHERE id = ?", (log_id,))
        record = cursor.fetchone()
        
        if not record:
            conn.close()
            return jsonify({"status": "error", "message": "Record not found"}), 404

        owner_id = record["OwnerId"]
        
        # 2. Prepare Salesforce Payload (Using global convert_to_salesforce_time for Beirut TZ)
        update_payload = {
            "Check_In__c": convert_to_salesforce_time(check_in),
            "break_in__c": convert_to_salesforce_time(break_in),
            "break_out__c": convert_to_salesforce_time(break_out),
            "Check_Out__c": convert_to_salesforce_time(check_out)
        }

        # 3. Update Salesforce FIRST
        try:
            try:
                date_obj = datetime.datetime.fromisoformat(record["timestamp"]).date()
                date_str = date_obj.isoformat()
            except:
                date_str = datetime.datetime.now().strftime("%Y-%m-%d")

            # Find SF Record ID
            query = f"SELECT Id FROM Daily_Report__c WHERE OwnerId = '{owner_id}' AND Date__c = {date_str} LIMIT 1"
            res = sf.query(query)
            
            if res["totalSize"] > 0:
                sf_id = res["records"][0]["Id"]
                sf.Daily_Report__c.update(sf_id, update_payload)
                print(f"[UPDATE] ✅ Updated Salesforce record {sf_id}")
            else:
                return jsonify({"status": "error", "message": "Record exists locally but not in Salesforce."}), 404

        except Exception as e:
            # If Salesforce API fails, the local DB is not updated
            return jsonify({"status": "error", "message": f"Salesforce unreachable: {str(e)}"}), 503

        # 4. Update SQLite only after Salesforce success
        cursor.execute("""
            UPDATE attendance_logs 
            SET check_in = ?, break_in = ?, break_out = ?, check_out = ?, sync_status = 'synced'
            WHERE id = ?
        """, (check_in, break_in, break_out, check_out, log_id))
        conn.commit()
        conn.close()
        print(f"[UPDATE] Updated local record ID {log_id}")

        return jsonify({"status": "success", "message": "Record updated"}), 200

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"status": "error", "message": str(e)}), 500

# ======================================
# 🔹 REPORTING ENDPOINT (Range, Early/Late Logic)
# ======================================
@app.route("/attendance/by_date", methods=["GET"])
def get_attendance_report():
    # 1. Get Query Params (Range support)
    start_str = request.args.get("start_date")
    end_str = request.args.get("end_date")

    if not start_str or not end_str:
        return jsonify({"status": "error", "message": "Start and End dates are required"}), 400

    try:
        print(f"\n--- 🗓️ Generating Report: {start_str} to {end_str} ---")

        # 2. Parse Dates
        try:
            start_date = datetime.datetime.strptime(start_str, "%Y-%m-%d").date()
            end_date = datetime.datetime.strptime(end_str, "%Y-%m-%d").date()
        except ValueError:
            return jsonify({"status": "error", "message": "Invalid date format. Use YYYY-MM-DD"}), 400

        # 3. Fetch Master Data
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT id, name, department, schedule FROM employees")
        all_employees = cursor.fetchall()

        # Fetch Logs for Date Range (Append time to cover full days)
        cursor.execute("""
            SELECT * FROM attendance_logs 
            WHERE timestamp BETWEEN ? AND ?
            ORDER BY timestamp ASC
        """, (f"{start_str}T00:00:00", f"{end_str}T23:59:59"))
        range_logs = cursor.fetchall()
        conn.close()

        # 4. Processing Setup
        BEIRUT_TZ = pytz.timezone('Asia/Beirut')
        now_beirut = datetime.datetime.now(BEIRUT_TZ)
        report = []

        # 5. Loop through Date Range
        delta = end_date - start_date
        for i in range(delta.days + 1):
            current_date = start_date + timedelta(days=i)
            current_date_str = current_date.strftime("%Y-%m-%d")
            day_name = current_date.strftime("%A")
            is_viewing_today = current_date == now_beirut.date()
            is_future = current_date > now_beirut.date()

            # Filter logs for this specific day
            day_specific_logs = [row for row in range_logs if row["timestamp"].startswith(current_date_str)]

            for emp in all_employees:
                emp_name = emp["name"]
                
                # Parse Schedule
                try:
                    schedule = json.loads(emp["schedule"]) if emp["schedule"] else {}
                except:
                    schedule = {}
                
                weekly = schedule.get("weekly", {})
                default_day = {"active": True, "start": "09:00", "end": "17:00", "is_remote": False}
                if day_name in ["Saturday", "Sunday"]: default_day["active"] = False     
                day_config = weekly.get(day_name, default_day)

                # Find Employee Logs
                person_day_logs = [row for row in day_specific_logs if row["employee_name"] == emp_name]
                
                # -----------------------------------------------------------
                # 🐛 BUG FIX: Don't look for action='checkin'. 
                # Look for a record that has a check_in TIMESTAMP.
                # This covers 'checkin', 'checkout', and 'remote_handoff' actions.
                # -----------------------------------------------------------
                entry_log = next((x for x in person_day_logs if x["check_in"]), None)

                # Variables
                status = "Unknown"
                check_in_time = None
                break_in_time = None  # New
                break_out_time = None # New
                check_out_time = None # New
                sync_status = "pending" # New
                
                minutes_late = 0
                minutes_early = 0
                shift_start_str = day_config.get("start", "09:00")
                shift_end_str = day_config.get("end", "17:00")

                # --- CALCULATIONS ---
                if entry_log:
                    # 🟢 FIX: If we found a log with a check_in time, they are Present/Remote
                    status = "Present"
                    if entry_log["action"] == "remote_handoff":
                        status = "Remote" # Or "Present (Remote)" depending on preference

                    sync_status = entry_log["sync_status"] # Get Sync Status

                    try:
                        # 1. Handle Check In Time
                        raw_ts = entry_log["check_in"]
                        if raw_ts:
                            ts_dt = datetime.datetime.fromisoformat(raw_ts.replace("Z", "+00:00")) if "T" in raw_ts else datetime.datetime.fromisoformat(raw_ts)
                            check_in_time = ts_dt.astimezone(BEIRUT_TZ)
                        
                        # 2. Handle Break In
                        if entry_log["break_in"]:
                            b_in_dt = datetime.datetime.fromisoformat(entry_log["break_in"].replace("Z", "+00:00"))
                            break_in_time = b_in_dt.astimezone(BEIRUT_TZ).isoformat()

                        # 3. Handle Break Out
                        if entry_log["break_out"]:
                            b_out_dt = datetime.datetime.fromisoformat(entry_log["break_out"].replace("Z", "+00:00"))
                            break_out_time = b_out_dt.astimezone(BEIRUT_TZ).isoformat()

                        # 4. Handle Check Out
                        if entry_log["check_out"]:
                            c_out_dt = datetime.datetime.fromisoformat(entry_log["check_out"].replace("Z", "+00:00"))
                            check_out_time = c_out_dt.astimezone(BEIRUT_TZ).isoformat()

                        # Create Shift Start Time Object
                        sh_h, sh_m = map(int, shift_start_str.split(":"))
                        shift_start_dt = BEIRUT_TZ.localize(
                            datetime.datetime.combine(current_date, datetime.time(hour=sh_h, minute=sh_m))
                        )

                        # Compare Times
                        if check_in_time and check_in_time > shift_start_dt:
                            # LATE Logic
                            diff = check_in_time - shift_start_dt
                            raw_late = int(diff.total_seconds() / 60)
                            minutes_late = raw_late if raw_late > 5 else 0
                        elif check_in_time:
                            # EARLY Logic
                            diff = shift_start_dt - check_in_time
                            minutes_early = int(diff.total_seconds() / 60)

                    except Exception as e:
                        print(f"Time Calc Error: {e}")
                else:
                    # Absent/Scheduled Logic
                    if is_future:
                        status = "Scheduled"
                    elif not day_config.get("active", True):
                        status = "Off Day"
                    elif day_config.get("is_remote", False):
                        status = "Remote"
                    else:
                        if is_viewing_today:
                            # Check if shift has started yet
                            try:
                                sh_h, sh_m = map(int, shift_start_str.split(":"))
                                shift_start_dt = BEIRUT_TZ.localize(
                                    datetime.datetime.combine(current_date, datetime.time(hour=sh_h, minute=sh_m))
                                )
                                status = "Absent" if now_beirut > shift_start_dt else "Scheduled"
                            except:
                                status = "Scheduled"
                        else:
                            status = "Absent"

                # Append Data
                report.append({
                    "id": f"{emp['id']}_{current_date_str}",
                    "date": current_date_str,
                    "name": emp_name,
                    "department": emp["department"] or "Unassigned",
                    "status": status,
                    "sync_status": sync_status, # New Field
                    "shift": f"{shift_start_str} - {shift_end_str}",
                    "check_in": check_in_time.isoformat() if check_in_time else None,
                    "break_in": break_in_time,   # New Field
                    "break_out": break_out_time, # New Field
                    "check_out": check_out_time, # New Field
                    "minutes_late": minutes_late,
                    "minutes_early": minutes_early
                })

        return jsonify({"status": "success", "data": report}), 200

    except Exception as e:
        print(f"❌ REPORT ERROR: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"status": "error", "message": str(e)}), 500


# ======================================
# 🔹 Export Panel Endpoints
# ======================================
@app.route("/employees", methods=["GET"])
def get_employees():
    """
    Fetches a list of ALL registered employees from the 'employees' table.
    """
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
       
        #  QUERY (Gets all registered users)
        # ---------------------------------------------------------
        
        # Check if the 'employees' table exists first to avoid crashing
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='employees'")
        table_exists = cursor.fetchone()

        if table_exists:
            cursor.execute("""
                SELECT DISTINCT name 
                FROM employees 
                ORDER BY name ASC
            """)
            rows = cursor.fetchall()
            employee_list = [row[0] for row in rows]
        else:
            # Fallback: If you don't have an SQL table and rely on the global list
            # We use the 'known_face_names' list from your recognition logic
            print("[WARNING] 'employees' table not found. Using in-memory list.")
            # Ensure 'known_face_names' is available globally
            global known_face_names 
            employee_list = sorted(list(set(known_face_names)))

        conn.close()
        return jsonify({"status": "success", "employees": employee_list})

    except Exception as e:
        print(f"[ERROR] Fetching employees: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500
@app.route("/attendance/filter", methods=["GET"])
def filter_attendance():
    """
    Returns DAILY SUMMARY rows (one per employee per day) including:
    - employee_name
    - date
    - check_in
    - check_out
    - break_in
    - break_out
    - is_remote_today
    - is_off_today
    - worked_method (Office / Remote Handoff / Scheduled Remote Day / OFF / Absent)
    """
    import json
    import datetime
    import sqlite3

    try:
        emp_name_filter = request.args.get("employee_name", "all")
        start_date = request.args.get("start_date")
        end_date = request.args.get("end_date")

        if not start_date:
            start_date = datetime.date.today().strftime("%Y-%m-%d")
        if not end_date:
            end_date = start_date

        # Build date list between start_date and end_date (inclusive)
        start_dt = datetime.datetime.strptime(start_date, "%Y-%m-%d").date()
        end_dt = datetime.datetime.strptime(end_date, "%Y-%m-%d").date()
        num_days = (end_dt - start_dt).days

        date_list = [
            (start_dt + datetime.timedelta(days=i)).strftime("%Y-%m-%d")
            for i in range(num_days + 1)
        ]

        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()

        # 1) Fetch all employees with schedule
        cur.execute("SELECT name, schedule FROM employees ORDER BY name ASC")
        employees = cur.fetchall()

        summaries = []

        for current_date in date_list:
            # Determine weekday name, e.g. "Monday"
            day_name = datetime.datetime.strptime(current_date, "%Y-%m-%d").strftime("%A")

            for emp in employees:
                name = emp["name"]
                schedule_json = emp["schedule"]

                if emp_name_filter != "all" and name != emp_name_filter:
                    continue

                # Parse schedule JSON
                try:
                    schedule = json.loads(schedule_json) if schedule_json else {}
                except:
                    schedule = {}

                weekly = schedule.get("weekly", {})
                today_cfg = weekly.get(day_name, {})

                is_active = today_cfg.get("active", False)
                is_remote = today_cfg.get("is_remote", False)
                is_off = not is_active

                # 2) Fetch today's attendance row (if exists)
                cur.execute(
                    """
                    SELECT id, action, check_in, check_out, break_in, break_out, timestamp
                    FROM attendance_logs
                    WHERE employee_name = ?
                    AND timestamp LIKE ?
                    ORDER BY id DESC LIMIT 1
                    """,
                    (name, f"{current_date}%"),
                )
                row = cur.fetchone()

                # 3) Determine worked_method
                if is_off:
                    worked_method = "OFF"
                elif row is None:
                    if is_remote:
                        worked_method = "Scheduled Remote Day"
                    else:
                        worked_method = "Absent"
                else:
                    # There is an attendance row
                    action = row["action"] or ""
                    if action == "remote_handoff":
                        worked_method = "Remote Handoff (Office → Home)"
                    else:
                        # Normal presence
                        worked_method = "Office"

                summary = {
                    "employee_name": name,
                    "date": current_date,
                    "check_in": row["check_in"] if row else None,
                    "check_out": row["check_out"] if row else None,
                    "break_in": row["break_in"] if row else None,
                    "break_out": row["break_out"] if row else None,
                    "is_remote_today": is_remote,
                    "is_off_today": is_off,
                    "worked_method": worked_method,
                }

                summaries.append(summary)

        conn.close()

        return jsonify({"status": "success", "logs": summaries})

    except Exception as e:
        print("[ERROR] Filtering logs:", e)
        return jsonify({"status": "error", "message": str(e)}), 500

# ======================================
# 🔹 REGISTRATION & MANAGEMENT ENDPOINTS
# ======================================

@app.route("/get_employee", methods=["GET"])
def get_employee():
    """Fetch all registered employees for the list view, including Department."""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT id, name, OwnerId, department FROM employees ORDER BY id DESC")
        rows = cursor.fetchall()
        conn.close()
        
        # Updated to include department
        employees = [{
            "id": r["id"], 
            "name": r["name"], 
            "ownerId": r["OwnerId"],
            "department": r["department"] 
        } for r in rows]
        
        return jsonify(employees), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/delete_employee", methods=["POST"])
def delete_employee():
    """Delete an employee from DB and in-memory lists."""
    try:
        data = request.get_json()
        emp_id = data.get("id")
        emp_name = data.get("name")

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM employees WHERE id = ?", (emp_id,))
        conn.commit()
        conn.close()

        global known_face_names, known_face_encodings, known_face_owner_ids
        if emp_name in known_face_names:
            index = known_face_names.index(emp_name)
            del known_face_names[index]
            del known_face_encodings[index]
            del known_face_owner_ids[index]
            print(f"🗑️ Deleted {emp_name} from memory.")

        return jsonify({"status": "success", "message": f"Deleted {emp_name}"}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/register_new_employee", methods=["POST"])
def register_new_employee():
    """
    Registers new employee with AI Face data + Department + Default Schedule
    """
    try:
        data = request.get_json()
        name = data.get("name", "").strip().lower()
        owner_id = data.get("ownerId", "").strip()
        department = data.get("department", "Unassigned") # <--- Get Dept
        images_base64 = data.get("images", [])

        if not name or not owner_id or len(images_base64) == 0:
            return jsonify({"status": "error", "message": "Missing data"}), 400

        print(f"📝 Starting registration for {name} ({department})...")

        # Check for duplicates
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT 1 FROM employees WHERE name = ?", (name,))
        if cursor.fetchone():
            conn.close()
            return jsonify({"status": "error", "message": "User already exists"}), 400

        # --- USE THE EXISTING FUNCTION FROM AI_UTILS ---
        encoding_blob, mean_embedding_np = process_and_average_faces(images_base64)
        
        if encoding_blob is None:
            conn.close()
            # mean_embedding_np contains the error message in this case
            return jsonify({"status": "error", "message": str(mean_embedding_np)}), 400

        # --- CREATE DEFAULT SCHEDULE (JSON) ---
        default_schedule = {
            "job_type": "Full-Time",
            "weekly": {
                "Monday": {"active": True, "start": "09:00", "end": "17:00", "is_remote": False},
                "Tuesday": {"active": True, "start": "09:00", "end": "17:00", "is_remote": False},
                "Wednesday": {"active": True, "start": "09:00", "end": "17:00", "is_remote": False},
                "Thursday": {"active": True, "start": "09:00", "end": "17:00", "is_remote": False},
                "Friday": {"active": True, "start": "09:00", "end": "17:00", "is_remote": False},
                "Saturday": {"active": False, "start": "09:00", "end": "17:00", "is_remote": False},
                "Sunday": {"active": False, "start": "09:00", "end": "17:00", "is_remote": False}
            }
        }
        schedule_json = json.dumps(default_schedule)

        # Insert into DB (With Dept & Schedule)
        cursor.execute(
            "INSERT INTO employees (name, face_encoding, OwnerId, department, schedule) VALUES (?, ?, ?, ?, ?)",
            (name, encoding_blob, owner_id, department, schedule_json)
        )
        conn.commit()
        conn.close()

        # Update Memory
        global known_face_names, known_face_encodings, known_face_owner_ids
        known_face_names.append(name)
        known_face_encodings.append(mean_embedding_np)
        known_face_owner_ids.append(owner_id)

        print(f"✅ Registered {name} successfully.")
        return jsonify({"status": "success", "message": "Employee registered successfully"}), 200

    except Exception as e:
        print(f"❌ Registration Fatal Error: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500

# ======================================
# 🔹  SCHEDULER ENDPOINTS
# ======================================

@app.route("/schedule", methods=["GET"])
def get_schedule():
    """Fetch schedule and department for the Settings Drawer."""
    name = request.args.get("name")
    if not name:
        return jsonify({"status": "error", "message": "Name is required"}), 400

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT schedule, department FROM employees WHERE name = ?", (name,))
    row = cursor.fetchone()
    conn.close()

    if not row:
        return jsonify({"status": "error", "message": "Employee not found"}), 404

    # Parse JSON string back to Dict
    schedule_data = {}
    if row["schedule"]:
        try:
            schedule_data = json.loads(row["schedule"])
        except:
            schedule_data = {} # Fallback if JSON is corrupt

    return jsonify({
        "status": "success",
        "schedule": schedule_data,
        "department": row["department"]
    })

@app.route("/schedule", methods=["POST"])
def update_schedule():
    """Update department and schedule from the Drawer."""
    try:
        data = request.json
        name = data.get("name")
        department = data.get("department")
        new_schedule = data.get("schedule")

        if not name:
            return jsonify({"status": "error", "message": "Missing name"}), 400

        # Convert Schedule Dict -> JSON String
        schedule_json = json.dumps(new_schedule)

        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("""
            UPDATE employees 
            SET department = ?, schedule = ?
            WHERE name = ?
        """, (department, schedule_json, name))
        
        if cursor.rowcount == 0:
            conn.close()
            return jsonify({"status": "error", "message": "Employee not found"}), 404

        conn.commit()
        conn.close()

        return jsonify({"status": "success", "message": "Profile updated successfully"})

    except Exception as e:
        print(f"❌ Update Error: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500

# ======================================
# 🔹 EXISTING FUNCTIONALITY
# ======================================

@app.route('/live_feed', methods=['POST'])
def live_feed():
    try:
        data = request.json
        img_b64 = data.get('image')
        
        if not img_b64:
             return jsonify({"face_found": False})

        # Decode image
        if "," in img_b64:
            img_b64 = img_b64.split(",")[1]
        img_bytes = base64.b64decode(img_b64)
        img_pil = Image.open(io.BytesIO(img_bytes)).convert("RGB")
        img_np = np.array(img_pil)

        # 1. Detect Face
        face_boxes = detect_faces(img_np)
        
        if not face_boxes:
            return jsonify({"face_found": False})

        # 2. Get Data for the main face
        box = face_boxes[0] # [x1, y1, x2, y2]
        
        # --- Run Emotion Detection ---
        emotion_label, smile_score = detect_emotion(img_np, box)

        # Optional: Get Landmarks if you still want to draw them
        # landmarks = get_face_landmarks(img_np, box)

        return jsonify({
            "face_found": True,
            "box": box,
            "emotion": emotion_label,    # Sent to React for the Label
            "smile_score": smile_score,  # Sent to React for the Gauge
            "name": "" # Leave empty for now, or connect your recognition logic
        })

    except Exception as e:
        print("Error in live_feed:", e)
        return jsonify({"error": str(e)}), 500

@app.route('/')
def home():
    print("[FLASK] Received request at /")
    return jsonify({"message": "Hello from Flask inside Android!"})

def start_flask():
    print("[FLASK] Starting Flask server...")

    def run_flask():
        # 0.0.0.0 allows emulator access through 10.0.2.2
        app.run(host="0.0.0.0", port=5000, debug=False, use_reloader=False)

    # Run Flask in a daemon thread so it doesn’t block the UI
    thread = threading.Thread(target=run_flask, daemon=True)
    thread.start()

    print("[FLASK] Flask thread started successfully!")