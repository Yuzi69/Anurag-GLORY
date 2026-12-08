import os
import sys
import json
import uuid
import random
import asyncio
from datetime import datetime
from aiohttp import web

import core
import match

USERS_FILE = "users.json"
SETTINGS_FILE = "settings.json"
SQUADS_STATE_FILE = "squads_state.json"
TG_USERS_FILE = "tg_users.json"
PORT = 26020

sessions = {}
console_subscribers = set()
recent_logs = []

active_squads = {}
pipeline_tasks = {}

tg_bot_instance = None


def set_tg_bot(bot):
    global tg_bot_instance
    tg_bot_instance = bot


def get_random_device():
    devices = core.load_device_details()
    if devices:
        return random.choice(devices)
    return {
        "model": "Realme RMX3700",
        "android": "14",
        "api": "34",
        "cpu": "ARM64 FP ASIMD AES | 2881 | 7",
        "gpu": "Mali-G710"
    }


async def notify_tg_user(chat_id, text, reply_markup=None):
    if tg_bot_instance and chat_id:
        try:
            await tg_bot_instance.send_message(
                chat_id=int(chat_id),
                text=text,
                reply_markup=reply_markup,
                parse_mode="Markdown"
            )
        except Exception as e:
            push_log(f"[TG-NOTIFY ERR] {e}")


async def edit_tg_progress(chat_id, message_id, text, reply_markup=None):
    if tg_bot_instance and chat_id and message_id:
        try:
            await tg_bot_instance.edit_message_text(
                chat_id=int(chat_id),
                message_id=int(message_id),
                text=text,
                reply_markup=reply_markup,
                parse_mode="Markdown"
            )
        except Exception:
            pass


def push_log(msg: str):
    ts = datetime.now().strftime("%H:%M:%S")
    formatted = f"[{ts}] {msg}"
    sys.__stdout__.write(formatted + "\n")
    sys.__stdout__.flush()

    recent_logs.append(formatted)
    if len(recent_logs) > 400:
        recent_logs.pop(0)
    for q in list(console_subscribers):
        try:
            q.put_nowait(formatted)
        except Exception:
            pass


class ConsoleRedirector:
    def write(self, text):
        cleaned = text.strip()
        if cleaned:
            push_log(cleaned)

    def flush(self):
        pass


sys.stdout = ConsoleRedirector()


def load_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def ensure_default_admin():
    users = load_json(USERS_FILE, {})
    if "GRV" not in users:
        users["GRV"] = {
            "password": "GRV001",
            "limit": 999999,
            "used": 0
        }
        save_json(USERS_FILE, users)


def save_squads_state():
    serializable = {}
    for sid, sq in active_squads.items():
        copy_sq = dict(sq)
        if copy_sq.get("status") in ("CREATING BOTS", "JOINING GUILD", "IN MATCH") and sid not in pipeline_tasks:
            copy_sq["status"] = "STOPPED"
        serializable[sid] = copy_sq
    save_json(SQUADS_STATE_FILE, serializable)


def load_squads_state():
    saved = load_json(SQUADS_STATE_FILE, {})
    if isinstance(saved, dict):
        for sid, sq in saved.items():
            if sq.get("status") in ("CREATING BOTS", "JOINING GUILD", "IN MATCH"):
                sq["status"] = "STOPPED"
                for p in sq.get("players", []):
                    p["status"] = "OFFLINE"
            active_squads[sid] = sq


ensure_default_admin()
load_squads_state()


def check_auth(request):
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        token = auth.split(" ", 1)[1].strip()
        return sessions.get(token)
    return None


def refund_tg_credit(tg_user_id, amount=1):
    if not tg_user_id:
        return
    tg_users = load_json(TG_USERS_FILE, {})
    uid_str = str(tg_user_id)
    if uid_str in tg_users:
        tg_users[uid_str]["credits"] = tg_users[uid_str].get("credits", 0) + amount
        save_json(TG_USERS_FILE, tg_users)
        push_log(f"[REFUND] +{amount} credit refunded to TG User {uid_str}")


async def serve_index(request):
    if os.path.exists("index.html"):
        return web.FileResponse("index.html")
    return web.Response(text="index.html not found", status=404)


async def api_get_settings(request):
    st = load_json(SETTINGS_FILE, {"title": "GAURAV GLORY BOT"})
    return web.json_response({"ok": True, "title": st.get("title", "GAURAV GLORY BOT")})


async def api_login(request):
    try:
        data = await request.json()
        u = data.get("username", "").strip()
        p = data.get("password", "").strip()
        users = load_json(USERS_FILE, {})
        if u in users and users[u].get("password") == p:
            token = str(uuid.uuid4())
            sessions[token] = u
            push_log(f"[AUTH] Operator '{u}' authenticated.")
            return web.json_response({"ok": True, "token": token})
        return web.json_response({"ok": False, "error": "Invalid username or password"}, status=401)
    except Exception as e:
        return web.json_response({"ok": False, "error": str(e)}, status=500)


async def api_user_profile(request):
    username = check_auth(request)
    if not username:
        return web.json_response({"ok": False}, status=401)
    users = load_json(USERS_FILE, {})
    u_data = users.get(username, {"limit": 0, "used": 0})
    remaining = max(0, u_data.get("limit", 0) - u_data.get("used", 0))
    return web.json_response({
        "ok": True,
        "username": username,
        "limit": u_data.get("limit", 0),
        "used": u_data.get("used", 0),
        "remaining": remaining
    })


async def api_get_squads(request):
    username = check_auth(request)
    if not username:
        return web.json_response({"ok": False}, status=401)
    safe_list = []
    for sq in active_squads.values():
        item = {k: v for k, v in sq.items() if k not in ("accounts", "token")}
        safe_list.append(item)
    return web.json_response({"ok": True, "squads": safe_list})


async def api_console_stream(request):
    token = request.query.get("token", "")
    if token not in sessions:
        return web.Response(status=401, text="Unauthorized")

    response = web.StreamResponse(
        status=200,
        reason='OK',
        headers={
            'Content-Type': 'text/event-stream',
            'Cache-Control': 'no-cache',
            'Connection': 'keep-alive',
        }
    )
    await response.prepare(request)
    for log in recent_logs[-50:]:
        await response.write(f"data: {log}\n\n".encode('utf-8'))

    queue = asyncio.Queue()
    console_subscribers.add(queue)
    try:
        while True:
            msg = await queue.get()
            await response.write(f"data: {msg}\n\n".encode('utf-8'))
    except asyncio.CancelledError:
        pass
    finally:
        console_subscribers.discard(queue)
    return response


def _render_bot_creation_animation(squad_id, clan_id, prefix, created_accs, stage_note):
    count = len(created_accs)
    bars = {
        0: "[■□□□□□□□□□] 10%",
        1: "[■■■□□□□□□□] 30%",
        2: "[■■■■■□□□□□] 55%",
        3: "[■■■■■■■■□□] 80%",
        4: "[■■■■■■■■■■] 100%",
    }
    bar_str = bars.get(count, "[■■■■■■■■■■] 100%")
    bot_lines = []
    for i in range(4):
        if i < count:
            bot_lines.append(f"✅ Bot {i+1}/4: `{created_accs[i]['name']}` (UID: `{created_accs[i]['ingame_id']}`)")
        elif i == count and count < 4:
            bot_lines.append(f"⏳ Bot {i+1}/4: _Generating account..._")
        else:
            bot_lines.append(f"⬜ Bot {i+1}/4: _Waiting in queue..._")

    return (
        f"⚙️ *LIVE BOT DEPLOYMENT — `{squad_id}`*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🏰 *Guild UID:* `{clan_id}` | *Prefix:* `{prefix}`\n"
        f"📊 *Progress:* `{bar_str}`\n\n"
        + "\n".join(bot_lines) +
        f"\n━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📡 *Status:* {stage_note}"
    )


async def pipeline_worker(
    squad_id: str,
    clan_id: str,
    region: str,
    matches_count: int,
    username: str,
    prefix: str,
    tg_user_id: int = None,
    tg_user_name: str = "",
    progress_msg_id: int = None
):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup

    push_log(f"=== SQUAD #{squad_id} INITIALIZED: Region={region} | Guild={clan_id} ===")
    cfg = await asyncio.to_thread(core.get_cfg_for_region, region)

    active_squads[squad_id] = {
        "squad_id": squad_id,
        "operator": username,
        "tg_user_id": tg_user_id,
        "tg_user_name": tg_user_name,
        "guild_id": clan_id,
        "region": region,
        "matches": matches_count,
        "status": "CREATING BOTS",
        "total_glory": 0,
        "last_glory_sync": "Pending",
        "players": [],
        "accounts": []
    }
    save_squads_state()

    squad_accounts = []
    attempt = 0
    max_attempts = 16

    while len(squad_accounts) < 4 and attempt < max_attempts:
        attempt += 1
        current_idx = len(squad_accounts) + 1
        device = get_random_device()
        push_log(f"[{squad_id}] Generating bot {current_idx}/4 (Attempt {attempt}, Device: {device['model']})...")
        try:
            acc = await asyncio.to_thread(core.create_one_account, current_idx, 4, cfg, prefix, device)
            if acc and acc.get("ingame_id"):
                squad_accounts.append(acc)
                active_squads[squad_id]["players"].append({
                    "name": acc["name"],
                    "id": acc["ingame_id"],
                    "status": "CREATED",
                    "glory": 0
                })
                push_log(f"  -> [OK] Bot {len(squad_accounts)}/4 Created: {acc['name']} (ID: {acc['ingame_id']})")
                if tg_user_id and progress_msg_id:
                    note = (
                        f"Creating bot {len(squad_accounts)+1}/4..."
                        if len(squad_accounts) < 4
                        else "All 4/4 Bots Created! Joining Guild..."
                    )
                    await edit_tg_progress(
                        tg_user_id,
                        progress_msg_id,
                        _render_bot_creation_animation(squad_id, clan_id, prefix, squad_accounts, note)
                    )
                if len(squad_accounts) < 4:
                    await asyncio.sleep(5.0)
            else:
                push_log(f"  -> [RETRY] Account failed, retrying in 4s...")
                await asyncio.sleep(4.0)
        except Exception as e:
            push_log(f"  -> [ERROR] Account creation error: {e}")
            await asyncio.sleep(4.0)

    if len(squad_accounts) < 4:
        push_log(f"[ERROR] Squad #{squad_id} could not get all 4 bots. Guild join aborted.")
        active_squads[squad_id]["status"] = "FAILED (REFUNDED)"
        save_squads_state()
        if tg_user_id:
            refund_tg_credit(tg_user_id, 1)
            fail_txt = (
                f"⚠️ *SQUAD #{squad_id} FAILED*\n\n"
                "Server busy hone ke karan 4 bots create nahi ho paye. Aapka *1 Credit* wapas account mein refund kar diya gaya hai!"
            )
            if progress_msg_id:
                await edit_tg_progress(tg_user_id, progress_msg_id, fail_txt)
            await notify_tg_user(
                tg_user_id,
                fail_txt,
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔄 Try Again", callback_data="menu_add_bot")]])
            )
        else:
            users = load_json(USERS_FILE, {})
            if username in users:
                users[username]["used"] = max(0, users[username]["used"] - 4)
                save_json(USERS_FILE, users)
        pipeline_tasks.pop(squad_id, None)
        return

    active_squads[squad_id]["accounts"] = squad_accounts
    active_squads[squad_id]["token"] = squad_accounts[0].get("jwt", "")
    save_squads_state()

    if tg_user_id:
        if progress_msg_id:
            await edit_tg_progress(
                tg_user_id,
                progress_msg_id,
                _render_bot_creation_animation(
                    squad_id, clan_id, prefix, squad_accounts,
                    "✅ 4/4 Bots Created! Joining Guild & Starting Matches..."
                ),
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🤖 Open My Bots & Glory", callback_data="menu_my_bots")]
                ])
            )
        bot_list_txt = "\n".join(
            f"   {idx}. `{acc['name']}` (UID: `{acc['ingame_id']}`)"
            for idx, acc in enumerate(squad_accounts, 1)
        )
        await notify_tg_user(
            tg_user_id,
            f"🎉 *AAPKE 4 BOTS CREATE HO CHUKE HAIN!* 🎉\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🆔 *Squad ID:* `{squad_id}`\n"
            f"🏰 *Target Guild:* `{clan_id}`\n\n"
            f"👾 *Created Bots:*\n{bot_list_txt}\n\n"
            f"⚡ Ab ye bots aapke Guild mein join hokar game khelna shuru kar rahe hain. Aap inki details aur live glory *My Bots* mein dekh sakte hain!",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🤖 My Bots & Live Glory", callback_data="menu_my_bots")]
            ])
        )

    active_squads[squad_id]["status"] = "JOINING GUILD"
    push_log(f"[{squad_id}] 4/4 Bots created! Sending Guild {clan_id} join requests...")
    joined_accounts = []

    for idx, acc in enumerate(squad_accounts):
        joined_ok = False
        for join_attempt in range(3):
            try:
                device = get_random_device()
                ok, msg = await core.join_clan_for_account(acc, clan_id, device)
                if ok:
                    joined_accounts.append(acc)
                    active_squads[squad_id]["players"][idx]["status"] = "JOINED"
                    push_log(f"  -> [JOINED] {acc['name']} joined Guild {clan_id}")
                    joined_ok = True
                    break
                else:
                    push_log(f"  -> Join retry ({join_attempt+1}/3): {msg}")
            except Exception as e:
                push_log(f"  -> Join error: {e}")
            await asyncio.sleep(1.5)
        if not joined_ok:
            active_squads[squad_id]["players"][idx]["status"] = "JOIN FAILED"

    if len(joined_accounts) < 4:
        push_log(f"[ERROR] Squad #{squad_id} incomplete guild joins ({len(joined_accounts)}/4). Match aborted.")
        active_squads[squad_id]["status"] = "ABORTED (JOIN ERROR)"
        save_squads_state()
        if tg_user_id:
            refund_tg_credit(tg_user_id, 1)
            await notify_tg_user(
                tg_user_id,
                f"⚠️ *GUILD JOIN FAILED ({len(joined_accounts)}/4)*\n\n"
                f"Guild `{clan_id}` mein bots auto-join nahi ho paye. Check karein ki Guild mein **Approval Method: Auto (Approve ON)** aur **Rank/Level/War: Default** set ho.\n\n"
                f"✅ Aapka *1 Credit* refund kar diya gaya hai!",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔄 Launch Again", callback_data="menu_add_bot")]])
            )
        pipeline_tasks.pop(squad_id, None)
        return

    active_squads[squad_id]["status"] = "IN MATCH"
    for p in active_squads[squad_id]["players"]:
        p["status"] = "PLAYING"
    save_squads_state()

    push_log(f"[{squad_id}] 4/4 Ready in Guild {clan_id}. Starting Matchmaking Loop...")
    try:
        await match.run_squad_game(joined_accounts, region_hint=region, max_matches=matches_count)
        active_squads[squad_id]["status"] = "FINISHED"
    except asyncio.CancelledError:
        push_log(f"[{squad_id}] Match stopped by operator.")
        active_squads[squad_id]["status"] = "STOPPED"
    except Exception as e:
        push_log(f"[{squad_id}] Match error: {e}")
        active_squads[squad_id]["status"] = "ERROR"
    finally:
        for p in active_squads[squad_id]["players"]:
            p["status"] = "OFFLINE"
        save_squads_state()
        pipeline_tasks.pop(squad_id, None)


def launch_squad_task(clan_id: str, region: str = "IND", matches: int = 0, prefix: str = "GAURAV",
                      operator: str = "GRV", tg_user_id: int = None, tg_user_name: str = "",
                      progress_msg_id: int = None):
    existing_nums = []
    for k in active_squads.keys():
        if k.startswith("SQ-") and k[3:].isdigit():
            existing_nums.append(int(k[3:]))
    next_num = (max(existing_nums) + 1) if existing_nums else 1
    squad_id = f"SQ-{next_num:02d}"

    task = asyncio.create_task(
        pipeline_worker(
            squad_id, clan_id, region, matches, operator, prefix,
            tg_user_id, tg_user_name, progress_msg_id
        )
    )
    pipeline_tasks[squad_id] = task
    return squad_id


async def refresh_glory_for_squads(target_sid: str = ""):
    targets = [active_squads[target_sid]] if target_sid and target_sid in active_squads else list(active_squads.values())
    if not targets:
        return 0

    updated = 0
    for sq in targets:
        sid = sq.get("squad_id")
        clan_id = sq.get("guild_id")
        region = sq.get("region", "IND")
        players = sq.get("players", [])
        accs = sq.get("accounts", [])

        token = sq.get("token")
        if not token and accs:
            token = accs[0].get("jwt")

        if (not token or not clan_id) and accs:
            try:
                device = get_random_device()
                oid, at, plat = await core.get_guest_token(accs[0]["uid"], accs[0]["pass"])
                cfg_local = core.build_region_cfg(region)
                login = await asyncio.to_thread(core.major_login, "[glory]", oid, at, cfg_local, plat, region, device)
                token = login.get("jwt")
                sq["token"] = token
            except Exception:
                pass

        if not token or not clan_id:
            continue

        glory_map = await asyncio.to_thread(core.get_clan_members_glory, token, clan_id, region)
        if glory_map is None and accs:
            try:
                device = get_random_device()
                oid, at, plat = await core.get_guest_token(accs[0]["uid"], accs[0]["pass"])
                cfg_local = core.build_region_cfg(region)
                login = await asyncio.to_thread(core.major_login, "[glory]", oid, at, cfg_local, plat, region, device)
                token = login.get("jwt")
                sq["token"] = token
                glory_map = await asyncio.to_thread(core.get_clan_members_glory, token, clan_id, region)
            except Exception:
                pass

        if glory_map is not None:
            tot = 0
            for p in players:
                uid_str = str(p.get("id"))
                if uid_str in glory_map:
                    g = glory_map[uid_str].get("total_glory", 0)
                    p["glory"] = g
                    tot += g
            sq["total_glory"] = tot
            sq["last_glory_sync"] = datetime.now().strftime("%H:%M:%S")
            updated += 1
            push_log(f"[GLORY SYNC] {sid} (Guild {clan_id}) => Total Glory: +{tot} (members={len(glory_map)})")
        else:
            push_log(f"[GLORY ERR] {sid} (Guild {clan_id}) => API returned None")

    if updated:
        save_squads_state()
    return updated


async def auto_glory_background_loop():
    while True:
        await asyncio.sleep(360)
        try:
            if active_squads:
                await refresh_glory_for_squads()
        except Exception as e:
            push_log(f"[AUTO-GLORY ERR] {e}")


def stop_squad_by_id(squad_id: str):
    if squad_id in pipeline_tasks:
        task = pipeline_tasks.pop(squad_id)
        task.cancel()
    if squad_id in active_squads:
        active_squads[squad_id]["status"] = "STOPPED"
        for p in active_squads[squad_id].get("players", []):
            p["status"] = "OFFLINE"
        save_squads_state()
        push_log(f"[STOP] Squad #{squad_id} stopped.")
        return True
    return False


def delete_squad_by_id(squad_id: str):
    if squad_id in pipeline_tasks:
        pipeline_tasks.pop(squad_id).cancel()
    if squad_id in active_squads:
        del active_squads[squad_id]
        save_squads_state()
        push_log(f"[DELETE] Squad #{squad_id} permanently deleted.")
        return True
    return False


async def resume_squad_by_id(squad_id: str):
    if squad_id not in active_squads:
        return False, "Squad not found"
    if squad_id in pipeline_tasks:
        return False, "Squad already running"

    sq = active_squads[squad_id]
    saved_accs = sq.get("accounts", [])
    if len(saved_accs) < 4:
        return False, "Bot credentials missing to resume"

    async def resume_worker():
        try:
            sq["status"] = "IN MATCH"
            for p in sq.get("players", []):
                p["status"] = "PLAYING"
            save_squads_state()
            push_log(f"[RESUME] Resuming Match Loop for {squad_id}...")
            await match.run_squad_game(saved_accs, region_hint=sq.get("region", "IND"), max_matches=sq.get("matches", 0))
            sq["status"] = "FINISHED"
        except asyncio.CancelledError:
            sq["status"] = "STOPPED"
        except Exception as e:
            sq["status"] = f"ERROR: {e}"
        finally:
            for p in sq.get("players", []):
                p["status"] = "OFFLINE"
            save_squads_state()
            pipeline_tasks.pop(squad_id, None)

    task = asyncio.create_task(resume_worker())
    pipeline_tasks[squad_id] = task
    return True, f"Squad #{squad_id} resumed"


async def api_start_pipeline(request):
    username = check_auth(request)
    if not username:
        return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)

    data = await request.json()
    clan_id = str(data.get("clan_id", "")).strip()
    region = str(data.get("region", "IND")).upper()
    matches = int(data.get("matches", 0))
    prefix = str(data.get("prefix", "GAURAV")).strip() or "GAURAV"

    if not clan_id or not clan_id.isdigit():
        return web.json_response({"ok": False, "error": "Guild UID must be numeric"}, status=400)

    users = load_json(USERS_FILE, {})
    u_data = users.get(username)
    if not u_data:
        return web.json_response({"ok": False, "error": "User record not found"}, status=400)

    remaining = u_data.get("limit", 0) - u_data.get("used", 0)
    if remaining < 4:
        return web.json_response({
            "ok": False,
            "error": f"Insufficient Quota! Required: 4, Available: {remaining}."
        }, status=403)

    u_data["used"] += 4
    save_json(USERS_FILE, users)

    squad_id = launch_squad_task(clan_id, region, matches, prefix, operator=username)
    return web.json_response({
        "ok": True,
        "squad_id": squad_id,
        "msg": f"Squad #{squad_id} launched with prefix '{prefix}' for Guild {clan_id}."
    })


async def api_stop_pipeline(request):
    username = check_auth(request)
    if not username:
        return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)

    try:
        data = await request.json()
    except Exception:
        data = {}
    squad_id = data.get("squad_id")

    if squad_id:
        if stop_squad_by_id(squad_id):
            return web.json_response({"ok": True, "msg": f"Squad #{squad_id} stopped."})
        return web.json_response({"ok": False, "error": "Squad not found"}, status=404)

    for sid in list(pipeline_tasks.keys()):
        stop_squad_by_id(sid)
    return web.json_response({"ok": True, "msg": "All active squads stopped."})


async def api_delete_squad(request):
    username = check_auth(request)
    if not username:
        return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)

    try:
        data = await request.json()
    except Exception:
        data = {}
    sid = data.get("squad_id")
    if delete_squad_by_id(sid):
        return web.json_response({"ok": True, "msg": f"Squad #{sid} deleted"})
    return web.json_response({"ok": False, "error": "Squad not found"}, status=404)


async def api_resume_squad(request):
    username = check_auth(request)
    if not username:
        return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)

    try:
        data = await request.json()
    except Exception:
        data = {}
    sid = data.get("squad_id")
    ok, msg = await resume_squad_by_id(sid)
    return web.json_response({"ok": ok, "msg": msg, "error": None if ok else msg}, status=200 if ok else 400)


async def api_refresh_glory(request):
    username = check_auth(request)
    if not username:
        return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)

    try:
        data = await request.json()
    except Exception:
        data = {}
    target_sid = data.get("squad_id", "")
    await refresh_glory_for_squads(target_sid)
    return web.json_response({"ok": True, "msg": "Glory refresh complete"})


app = web.Application()
app.router.add_get("/", serve_index)
app.router.add_get("/index.html", serve_index)
app.router.add_get("/api/settings", api_get_settings)
app.router.add_post("/api/login", api_login)
app.router.add_get("/api/user_profile", api_user_profile)
app.router.add_get("/api/squads", api_get_squads)
app.router.add_get("/api/console", api_console_stream)
app.router.add_post("/api/start_pipeline", api_start_pipeline)
app.router.add_post("/api/stop_pipeline", api_stop_pipeline)
app.router.add_post("/api/delete_squad", api_delete_squad)
app.router.add_post("/api/resume_squad", api_resume_squad)
app.router.add_post("/api/refresh_glory", api_refresh_glory)

if __name__ == "__main__":
    push_log(f"Server online on http://localhost:{PORT}")
    web.run_app(app, host="0.0.0.0", port=PORT)
