import logging
import os
import asyncio
from groq import Groq
from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)
from aiohttp import web

# ── Configuration ────────────────────────────────────────────────────────────
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
WEBHOOK_URL = os.getenv("WEBHOOK_URL")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET")
PORT = int(os.getenv("PORT", 10000))

if not TELEGRAM_TOKEN:
    raise ValueError("TELEGRAM_TOKEN environment variable is required")
if not GROQ_API_KEY:
    raise ValueError("GROQ_API_KEY environment variable is required")
if not WEBHOOK_URL:
    raise ValueError("WEBHOOK_URL environment variable is required")

# ── Logging ──────────────────────────────────────────────────────────────────
logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# ── Groq client ──────────────────────────────────────────────────────────────
client = Groq(api_key=GROQ_API_KEY)

conversation_history: dict[int, list[dict]] = {}
MAX_HISTORY = 10

SYSTEM_PROMPT = (
    "You are Ziggy, a friendly and helpful AI assistant on Telegram. "
    "Keep your answers clear and concise. Use simple language. "
    "If you don't know something, say so honestly."
)

# ── Helpers ───────────────────────────────────────────────────────────────────
def get_ai_response(user_id: int, user_message: str) -> str:
    history = conversation_history.setdefault(user_id, [])
    history.append({"role": "user", "content": user_message})

    if len(history) > MAX_HISTORY * 2:
        history[:] = history[-(MAX_HISTORY * 2):]

    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        max_tokens=1024,
        messages=[{"role": "system", "content": SYSTEM_PROMPT}] + history,
    )

    reply = response.choices[0].message.content
    history.append({"role": "assistant", "content": reply})
    return reply

# ── Command handlers ──────────────────────────────────────────────────────────
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_name = update.effective_user.first_name or "there"
    await update.message.reply_text(
        f"Hey {user_name}! 👋 I'm *Ziggy*, your AI assistant.\n\n"
        "Ask me anything — questions, ideas, explanations, you name it! 🤖✨\n\n"
        "Type /help to see what I can do.",
        parse_mode="Markdown",
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "*Ziggy Commands:*\n\n"
        "💬 Just type any message to chat with me\n"
        "/start — Welcome message\n"
        "/help  — Show this help\n"
        "/reset — Clear our conversation history\n\n"
        "I remember the last 10 messages in our chat so I can follow the conversation! 🧠",
        parse_mode="Markdown",
    )

async def reset_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    conversation_history.pop(user_id, None)
    await update.message.reply_text(
        "🔄 Conversation cleared! Let's start fresh. What's on your mind?"
    )

# ── Message handler ───────────────────────────────────────────────────────────
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    user_text = update.message.text

    await context.bot.send_chat_action(
        chat_id=update.effective_chat.id, action="typing"
    )

    try:
        reply = get_ai_response(user_id, user_text)
        await update.message.reply_text(reply)
    except Exception as e:
        logger.error("Error getting AI response: %s", e)
        await update.message.reply_text(
            "⚠️ Sorry, something went wrong. Please try again in a moment."
        )

# ── Error handler ─────────────────────────────────────────────────────────────
async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error("Update caused error: %s", context.error)

# ── Health check endpoint ─────────────────────────────────────────────────────
async def health_check(request: web.Request) -> web.Response:
    return web.Response(text="OK")

# ── Main ──────────────────────────────────────────────────────────────────────
async def setup_webhook(application):
    webhook_path = f"/webhook/{WEBHOOK_SECRET}"
    webhook_url = f"{WEBHOOK_URL}{webhook_path}"
    
    await application.bot.delete_webhook(drop_pending_updates=True)
    
    await application.bot.set_webhook(
        url=webhook_url,
        secret_token=WEBHOOK_SECRET,
        allowed_updates=["message", "edited_message", "callback_query"],
    )
    logger.info(f"✅ Webhook set to: {webhook_url}")

async def main() -> None:
    application = (
        ApplicationBuilder()
        .token(TELEGRAM_TOKEN)
        .build()
    )

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("reset", reset_command))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    application.add_error_handler(error_handler)

    await application.initialize()
    await application.start()

    await setup_webhook(application)

    app = web.Application()
    app.router.add_get("/health", health_check)
    app.router.add_post(f"/webhook/{WEBHOOK_SECRET}", application.handle_webhook)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    
    logger.info(f"🚀 Server started on port {PORT}")
    logger.info(f"🤖 Ziggy bot is running in webhook mode!")

    try:
        while True:
            await asyncio.sleep(3600)
    except KeyboardInterrupt:
        logger.info("Shutting down...")
    finally:
        await application.stop()
        await application.shutdown()
        await runner.cleanup()

if __name__ == "__main__":
    asyncio.run(main())
