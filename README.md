# MONO Closet — Telegram bot starter

This is a starter project for a private Telegram wardrobe bot for two people.

## Included now
- Separate wardrobe records per Telegram user
- Add clothing photos by category
- List saved clothing
- Basic random outfit combinations (not generative AI)
- Capture the private channel ID after the bot receives a channel post
- Publish a saved clothing item to the channel
- Access allow-list

## Not included yet
- Real AI image recognition or stylist recommendations
- Live weather
- Cloud image storage / multi-device sync
- Calendar and favorites
These are planned next stages.

## 1. Create `.env`
Copy `.env.example` to `.env` and fill in:
- `BOT_TOKEN`: token from BotFather (keep private)
- `OWNER_ID`: your Telegram numeric ID
- `ALLOWED_USER_IDS`: comma-separated IDs for both users

Do not send the token in chat or commit `.env` to Git.

## 2. Get Telegram IDs
Open the bot and send `/id`. Both people should do this.
Put both numeric IDs in `ALLOWED_USER_IDS`. Put the owner's ID in `OWNER_ID`.

## 3. Install and run
Python 3.11+ recommended.

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
python bot.py
```

## 4. Connect the private channel
The bot must be an administrator with permission to post messages.
After the bot is running, publish a normal test message in the private channel.
The bot receives the `channel_post` update and stores the channel ID.
Then use `/publish ITEM_ID` in the bot to publish a saved item.

## Important
The bot must keep running on a server for 24/7 operation. A local computer or phone that is switched off cannot host it continuously.
Use a hosting service with environment variables/secrets. Never paste the BotFather token into public chats.