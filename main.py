import os

from pyrogram import Client


app_id = int(os.environ["API_ID"])
app_key = os.environ["API_HASH"]
token = os.environ["BOT_TOKEN"]

app = Client(
    "zipBot",
    app_id,
    app_key,
    bot_token=token,
    plugins={"root": "bot"},
)


if __name__ == "__main__":
    os.makedirs("static", exist_ok=True)
    app.run()
