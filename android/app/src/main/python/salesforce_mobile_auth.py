import time
import jwt
import requests
from simple_salesforce import Salesforce
import os
from com.chaquo.python import Python

# ========================================
# SALESFORCE CONFIG
# ========================================
SF_CLIENT_ID = "example"
SF_USERNAME = "example@.com"
SF_LOGIN_URL = "https://login.salesforce.com"

PRIVATE_KEY_NAME = "server.key"

sf_token = None
sf_instance = None


# ========================================
# HELPER — Load server.key from Android Assets
# ========================================
def load_private_key():
    """
    Loads server.key from:
    /data/user/0/<package>/files/keys/server.key
    This folder must be created by MainActivity.
    """

    try:
        context = Python.getPlatform().getApplication()
        files_dir = context.getFilesDir().getAbsolutePath()
        key_path = os.path.join(files_dir, "keys", PRIVATE_KEY_NAME)

        if not os.path.exists(key_path):
            print(f"❌ ERROR: server.key not found at {key_path}")
            return None

        with open(key_path, "r") as f:
            key_data = f.read()

        print(f"🔑 Loaded server.key successfully from: {key_path}")
        return key_data

    except Exception as e:
        print(f"❌ Exception loading server.key: {e}")
        return None


# ========================================
# JWT Authentication
# ========================================
def authenticate_with_jwt():
    global sf_token, sf_instance

    private_key = load_private_key()
    if not private_key:
        raise Exception("Missing private key. Cannot authenticate to Salesforce.")

    payload = {
        "iss": SF_CLIENT_ID,
        "sub": SF_USERNAME,
        "aud": SF_LOGIN_URL,
        "exp": int(time.time()) + 300
    }

    encoded_jwt = jwt.encode(payload, private_key, algorithm="RS256")

    response = requests.post(
        SF_LOGIN_URL + "/services/oauth2/token",
        data={
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            "assertion": encoded_jwt
        }
    ).json()

    if "access_token" not in response:
        print("❌ Salesforce JWT Login Failed:", response)
        raise Exception("JWT login failed.")

    sf_token = response["access_token"]
    sf_instance = response["instance_url"]

    print("✅ Salesforce JWT authenticated successfully.")

    return Salesforce(instance_url=sf_instance, session_id=sf_token)


# ========================================
# Return working Salesforce connection
# ========================================
def get_salesforce():
    global sf_token, sf_instance

    if sf_token is None:
        return authenticate_with_jwt()

    try:
        # Test if token still works
        sf = Salesforce(instance_url=sf_instance, session_id=sf_token)
        sf.query("SELECT Id FROM User LIMIT 1")
        print("🔄 Salesforce session OK (reused token).")
        return sf
    except Exception:
        print("🔁 Salesforce token expired → Re-authenticating...")
        return authenticate_with_jwt()


# ========================================
# Health Check
# ========================================
def test_salesforce_online():
    try:
        sf = get_salesforce()
        sf.query("SELECT Id FROM User LIMIT 1")
        print("🟢 Salesforce is ONLINE.")
        return True
    except Exception as e:
        print(f"🔴 Salesforce OFFLINE: {e}")
        return False
