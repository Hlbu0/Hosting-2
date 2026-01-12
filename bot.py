"""
Telegram Hosting Bot (Single File)
- Long polling using python-telegram-bot (async)
- Optional health server on / and /health using aiohttp (for hosting platforms that expect a PORT)

ENV VARS:
- TELEGRAM_TOKEN  (required)
- PORT            (optional, default 8080)
- APP_NAME        (optional)

Run:
  pip install -r requirements.txt
  python bot.py
"""

import os
import asyncio
import logging
import sys
from dataclasses import dataclass

from aiohttp import web
from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import Application, CommandHandler, ContextTypes


# -------------------------
# Config
# -------------------------
@dataclass(frozen=True)
class Config:
    token: str
    port: int
    app_name: str


def get_config() -> Config:
    token = os.getenv("TELEGRAM_TOKEN", "").strip()
    if not token:
        raise RuntimeError(
            "Missing TELEGRAM_TOKEN environment variable.\n"
            "Set it in your hosting platform's Environment Variables."
        )

    port_str = os.getenv("PORT", "8080").strip()
    try:
        port = int(port_str)
    except ValueError:
        port = 8080

    app_name = os.getenv("APP_NAME", "HostingBot").strip() or "HostingBot"
    return Config(token=token, port=port, app_name=app_name)


# -------------------------
# Logging
# -------------------------
def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        handlers=[logging.StreamHandler(sys.stdout)],
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("aiohttp").setLevel(logging.WARNING)


# -------------------------
# Health Server
# -------------------------
log_health = logging.getLogger("health")


async def _ping(_: web.Request) -> web.Response:
    return web.json_response({"ok": True, "service": "telegram-bot"})


async def start_health_server(port: int) -> web.AppRunner:
    app = web.Application()
    app.router.add_get("/", _ping)
    app.router.add_get("/health", _ping)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host="0.0.0.0", port=port)
    await site.start()

    log_health.info("Health server running on 0.0.0.0:%s", port)
    return runner


async def stop_health_server(runner: web.AppRunner) -> None:
    try:
        await runner.cleanup()
    except Exception:
        pass


# -------------------------
# Bot Handlers
# -------------------------
log_handlers = logging.getLogger("handlers")

WELCOME_TEXT = """
👋 أهلاً! أنا بوت استضافة جاهز للتشغيل على أي منصة.

الأوامر:
• /start — بدء
• /ping — اختبار سريع
• /id — معلومات عنك

✅ نصيحة: لا تضع التوكن داخل الكود، استخدم Environment Variables.
""".strip()


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        await update.message.reply_text(WELCOME_TEXT)


async def ping_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        await update.message.reply_text("✅ Pong!")


async def id_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    u = update.effective_user
    chat = update.effective_chat
    username = f"@{u.username}" if u and u.username else "(none)"
    text = (
        f"👤 User ID: <code>{u.id if u else 'n/a'}</code>\n"
        f"💬 Chat ID: <code>{chat.id if chat else 'n/a'}</code>\n"
        f"🧾 Username: {username}"
    )
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    log_handlers.exception("Unhandled error: %s", context.error)


# -------------------------
# Main
# -------------------------
log_main = logging.getLogger("main")


async def run() -> None:
    setup_logging()
    cfg = get_config()

    # Start health server (optional but useful for hosts)
    runner = await start_health_server(cfg.port)

    # Build bot app
    app = (
        Application.builder()
        .token(cfg.token)
        .concurrent_updates(True)
        .build()
    )

    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("ping", ping_cmd))
    app.add_handler(CommandHandler("id", id_cmd))
    app.add_error_handler(on_error)

    log_main.info("Starting bot: %s", cfg.app_name)

    # Start polling
    await app.initialize()
    await app.start()
    await app.updater.start_polling(drop_pending_updates=True)

    try:
        while True:
            await asyncio.sleep(3600)
    finally:
        log_main.info("Stopping...")
        await app.updater.stop()
        await app.stop()
        await app.shutdown()
        await stop_health_server(runner)


def main() -> None:
    asyncio.run(run())


if __name__ == "__main__":
    main()
