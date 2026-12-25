import requests
import json
import sys
from pathlib import Path
sys.path.append(str(Path(__file__).parent))
from config import get_setting

def diagnose_telegram():
    token = get_setting("telegram_bot_token")
    if not token or token == "********":
        print("❌ Error: Telegram Bot Token is missing or masked. Please enter it in the dashboard settings.")
        return

    print(f"--- Telegram Diagnostic Tool ---")
    print(f"Token: {token[:10]}...{token[-5:]}")
    
    # 1. Test getMe
    print("\n1. Testing Bot Token (getMe)...")
    try:
        r = requests.get(f"https://api.telegram.org/bot{token}/getMe", timeout=10)
        data = r.json()
        if data.get("ok"):
            bot = data["result"]
            print(f"[OK] Bot is valid! Name: @{bot['username']} (ID: {bot['id']})")
        else:
            print(f"[ERROR] Bot Token is INVALID. API returned: {data.get('description')}")
            return
    except Exception as e:
        print(f"[ERROR] Connection error: {e}")
        return

    # 2. Test getUpdates
    print("\n2. Looking for Recent Activity (getUpdates)...")
    try:
        r = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=10)
        data = r.json()
        if data.get("ok"):
            updates = data.get("result", [])
            if not updates:
                print("[INFO] No recent messages found. TIP: Add the bot to your channel/group and post a test message there, then run this again.")
            else:
                print(f"[OK] Found {len(updates)} recent updates.")
                for u in updates:
                    chat = None
                    if "message" in u: chat = u["message"]["chat"]
                    elif "channel_post" in u: chat = u["channel_post"]["chat"]
                    elif "my_chat_member" in u: chat = u["my_chat_member"]["chat"]
                    
                    if chat:
                        print(f"   - Chat Found! Title: '{chat.get('title', 'N/A')}' | ID: {chat['id']} | Type: {chat['type']}")
        else:
            print(f"[ERROR] Could not get updates: {data.get('description')}")
    except Exception as e:
        print(f"[ERROR] Error getting updates: {e}")

    # 3. Test handle
    target = get_setting("telegram_channel_id")
    print(f"\n3. Verifying Target Chat: {target}")
    if not target:
        print("[ERROR] No target Chat ID/Handle configured.")
    else:
        try:
            # Try a low-cost call like getChat
            r = requests.get(f"https://api.telegram.org/bot{token}/getChat", params={"chat_id": target}, timeout=10)
            data = r.json()
            if data.get("ok"):
                chat = data["result"]
                print(f"[OK] Target matched! Title: {chat.get('title')} | ID: {chat['id']}")
            else:
                print(f"[ERROR] Target NOT FOUND: {data.get('description')}")
                print(f"   TIP: If using a handle like @shoppsecrets, ensure the bot is an ADMIN in that channel.")
        except Exception as e:
            print(f"[ERROR] Error verifying target: {e}")

if __name__ == "__main__":
    diagnose_telegram()
