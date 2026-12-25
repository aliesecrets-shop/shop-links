import requests
import json
import sys
from pathlib import Path
sys.path.append(str(Path(__file__).parent))
from config import get_setting

def find_telegram_ids():
    token = get_setting("telegram_bot_token")
    if not token:
        print("Error: No Telegram bot token configured.")
        return

    print(f"Checking updates for bot token: {token[:10]}...")
    url = f"https://api.telegram.org/bot{token}/getUpdates"
    
    try:
        resp = requests.get(url, timeout=20)
        data = resp.json()
        
        if not data.get("ok"):
            print(f"Error from Telegram API: {data.get('description')}")
            return

        updates = data.get("result", [])
        if not updates:
            print("No recent updates found. TIP: Post a message in the channel/group where the bot is an admin, then run this script again.")
            return

        print("\n--- Potential Chat IDs Found ---")
        found = False
        for update in updates:
            chat = None
            if "message" in update:
                chat = update["message"]["chat"]
            elif "channel_post" in update:
                chat = update["channel_post"]["chat"]
            elif "my_chat_member" in update:
                chat = update["my_chat_member"]["chat"]
                
            if chat:
                found = True
                chat_id = chat.get("id")
                chat_title = chat.get("title", "No Title")
                chat_username = chat.get("username", "No Username")
                chat_type = chat.get("type")
                print(f"Type: {chat_type} | ID: {chat_id} | Title: {chat_title} | Username: @{chat_username}")
        
        if not found:
            print("No chat objects found in the updates.")
            
    except Exception as e:
        print(f"Exception: {e}")

if __name__ == "__main__":
    find_telegram_ids()
