import asyncio
from aiohttp import web
import dashboard
import tg_bot

BOT_TOKEN = ""
ADMIN_ID = int("")
WEB_PORT = dashboard.PORT


async def main():
    if not BOT_TOKEN:
        print("[ERROR] BOT_TOKEN missing in start.py")
        return

    runner = web.AppRunner(dashboard.app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", WEB_PORT)
    await site.start()
    dashboard.push_log(f"[SYSTEM] Web Dashboard online on http://0.0.0.0:{WEB_PORT}")

    tg_app = tg_bot.build_application(BOT_TOKEN, ADMIN_ID)
    await tg_app.initialize()
    await tg_app.start()
    await tg_app.updater.start_polling(drop_pending_updates=True)
    dashboard.push_log("[SYSTEM] Telegram Bot polling active!")

    glory_task = asyncio.create_task(dashboard.auto_glory_background_loop())
    payment_task = asyncio.create_task(tg_bot.auto_payment_poller_loop(tg_app.bot))

    try:
        await asyncio.Event().wait()
    except (KeyboardInterrupt, asyncio.CancelledError):
        dashboard.push_log("[SYSTEM] Shutting down...")
    finally:
        glory_task.cancel()
        payment_task.cancel()
        await tg_app.updater.stop()
        await tg_app.stop()
        await tg_app.shutdown()
        await runner.cleanup()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nStopped.")
