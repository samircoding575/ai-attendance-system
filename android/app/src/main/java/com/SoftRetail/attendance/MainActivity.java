package com.SoftRetail.attendance; 

import android.os.Bundle;
import com.getcapacitor.BridgeActivity;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import android.Manifest;
import android.content.pm.PackageManager;
import androidx.core.app.ActivityCompat;
import androidx.core.content.ContextCompat;
import android.util.Log; // Import for better logging

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;

public class MainActivity extends BridgeActivity {

    private static final String TAG = "ATTENDANCE_APP"; // Tag for Android logging
    private static final int CAMERA_PERMISSION_CODE = 101;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        // 1. MUST CALL super.onCreate() FIRST!
        super.onCreate(savedInstanceState); 

        // 2. Request initial permissions (Camera)
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA)
                != PackageManager.PERMISSION_GRANTED) {
            ActivityCompat.requestPermissions(this,
                    new String[]{Manifest.permission.CAMERA},
                    CAMERA_PERMISSION_CODE);
        }

        // 3. Initialize Python (Chaquopy)
        if (!Python.isStarted()) {
            Python.start(new AndroidPlatform(this));
        }
         copySalesforceKey();
        // 4. Copy SQLite database to internal storage
        copyDatabaseIfNeeded();
        // 5. START FLASK SERVER 🚀 (Executed on a separate thread)
        new Thread(() -> {
            try {
                // Introduce a slight delay if necessary, ensuring Python is fully ready
                Thread.sleep(1500); 
                
                Python py = Python.getInstance();
                PyObject serverModule = py.getModule("server");
                
                // This call blocks this background thread, allowing the Flask server 
                // to run without freezing the UI thread.
                serverModule.callAttr("start_flask");
                
                Log.d(TAG, "✅ Flask server is running in the background.");
            } catch (Exception e) {
                Log.e(TAG, "❌ Error starting Flask server: " + e.getMessage());
                e.printStackTrace();
            }
        }).start();
    }
    private void copySalesforceKey() {
    try {
        File keyDir = new File(getFilesDir(), "keys");
        if (!keyDir.exists()) keyDir.mkdirs();

        File keyFile = new File(keyDir, "server.key");

        if (!keyFile.exists()) {
            InputStream is = getAssets().open("keys/server.key");
            FileOutputStream os = new FileOutputStream(keyFile);

            byte[] buffer = new byte[1024];
            int length;
            while ((length = is.read(buffer)) > 0) {
                os.write(buffer, 0, length);
            }
            os.flush();
            os.close();
            is.close();

            Log.d(TAG, "✅ server.key copied to: " + keyFile.getAbsolutePath());
        } else {
            Log.d(TAG, "🔑 server.key already exists.");
        }

    } catch (Exception e) {
        Log.e(TAG, "❌ Failed to copy server.key: " + e.getMessage());
    }
}


    // 🔹 Helper: Copy attendance.db from assets if it does not exist
    private void copyDatabaseIfNeeded() {
        String dbName = "attendance.db";
        File dbFile = new File(getFilesDir(), dbName);

        if (!dbFile.exists()) {
            try (InputStream is = getAssets().open("db/" + dbName);
                 OutputStream os = new FileOutputStream(dbFile)) {

                byte[] buffer = new byte[1024];
                int length;
                while ((length = is.read(buffer)) > 0) {
                    os.write(buffer, 0, length);
                }
                os.flush();
                Log.d(TAG, "✅ Database copied to internal storage: " + dbFile.getAbsolutePath());

            } catch (Exception e) {
                Log.e(TAG, "❌ Failed to copy database: " + e.getMessage());
                e.printStackTrace();
            }
        } else {
            Log.d(TAG, "✅ Database already exists: " + dbFile.getAbsolutePath());
        }
    }


}