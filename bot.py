import json
import logging
import os
import subprocess
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)


logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)
ALLOWED_CHAT_ID = 1534371609

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
KEYS_FILE = DATA_DIR / "apikeys.json"

# State keys in user_data.
STATE = "state"
PENDING_TOKEN = "pending_token"
PENDING_CREATE_NAME = "pending_create_name"
ACTIVE_KEY_ID = "active_key_id"
CREATE_DRAFT = "create_draft"
SIZE_PAGE_SIZE = 10
IMAGE_PAGE_SIZE = 10

@dataclass
class ApiKey:
    id: str
    label: str
    token: str
    created_at: str


def ensure_data_file() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not KEYS_FILE.exists():
        KEYS_FILE.write_text(json.dumps({"keys": []}, indent=2), encoding="utf-8")


def load_keys() -> list[ApiKey]:
    ensure_data_file()
    raw = json.loads(KEYS_FILE.read_text(encoding="utf-8"))
    keys = raw.get("keys", [])
    return [ApiKey(**item) for item in keys]


def save_keys(keys: list[ApiKey]) -> None:
    ensure_data_file()
    payload = {"keys": [k.__dict__ for k in keys]}
    KEYS_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def mask_token(token: str) -> str:
    if len(token) < 8:
        return "***"
    return f"{token[:4]}...{token[-4:]}"


def get_active_key(context: ContextTypes.DEFAULT_TYPE) -> ApiKey | None:
    key_id = context.user_data.get(ACTIVE_KEY_ID)
    if not key_id:
        return None
    for key in load_keys():
        if key.id == key_id:
            return key
    return None


async def ensure_authorized(update: Update) -> bool:
    chat = update.effective_chat
    if not chat or chat.id == ALLOWED_CHAT_ID:
        return True

    msg = "Unauthorized chat."
    if update.callback_query:
        await update.callback_query.answer(msg, show_alert=True)
    elif update.effective_message:
        await update.effective_message.reply_text(msg)
    return False


def run_doctl(token: str, args: list[str]) -> tuple[bool, str]:
    cmd = ["doctl", "--access-token", token, *args]
    try:
        result = subprocess.run(
            cmd,
            text=True,
            capture_output=True,
            timeout=90,
            check=False,
        )
    except FileNotFoundError:
        return False, "Command `doctl` tidak ditemukan. Install dulu doctl."
    except subprocess.TimeoutExpired:
        return False, "Perintah doctl timeout."

    if result.returncode != 0:
        err = result.stderr.strip() or result.stdout.strip() or "Unknown doctl error"
        return False, err
    return True, result.stdout.strip()


def run_doctl_json(token: str, args: list[str]) -> tuple[bool, Any]:
    ok, out = run_doctl(token, [*args, "--output", "json"])
    if not ok:
        return False, out
    try:
        return True, json.loads(out or "[]")
    except json.JSONDecodeError:
        return False, "Output JSON dari doctl tidak valid."


async def show_start_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    keys = load_keys()
    buttons = []
    for key in keys:
        buttons.append(
            [InlineKeyboardButton(f"{key.label} ({mask_token(key.token)})", callback_data=f"use:{key.id}")]
        )
    buttons.append([InlineKeyboardButton("Input API Key Baru", callback_data="add:key")])

    text = "Pilih API key DigitalOcean yang sudah ada, atau tambah API key baru."
    markup = InlineKeyboardMarkup(buttons)

    if update.message:
        await update.message.reply_text(text, reply_markup=markup)
    elif update.callback_query:
        await update.callback_query.edit_message_text(text, reply_markup=markup)


def management_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("List Droplet", callback_data="menu:list"),
                InlineKeyboardButton("Billing", callback_data="menu:billing"),
            ],
            [
                InlineKeyboardButton("Reboot", callback_data="menu:reboot"),
                InlineKeyboardButton("Power Off", callback_data="menu:poweroff"),
            ],
            [
                InlineKeyboardButton("Delete", callback_data="menu:delete"),
                InlineKeyboardButton("Create Droplet", callback_data="menu:create"),
            ],
            [InlineKeyboardButton("Ganti API Key", callback_data="menu:switch")],
        ]
    )


async def show_management_menu(update: Update, context: ContextTypes.DEFAULT_TYPE, note: str = "") -> None:
    key = get_active_key(context)
    if not key:
        await show_start_menu(update, context)
        return

    text = (
        f"API key aktif: {key.label} ({mask_token(key.token)})\n\n"
        "Pilih aksi untuk droplet:"
    )
    if note:
        text = f"{note}\n\n{text}"

    if update.callback_query:
        await update.callback_query.edit_message_text(text, reply_markup=management_keyboard())
    elif update.message:
        await update.message.reply_text(text, reply_markup=management_keyboard())


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update):
        return
    context.user_data[STATE] = None
    await show_start_menu(update, context)


async def apikey(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update):
        return
    await show_start_menu(update, context)


async def menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update):
        return
    await show_management_menu(update, context)


async def billing(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update):
        return
    await show_billing_balance(update, context)


async def list_droplets(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    key = get_active_key(context)
    if not key:
        await show_start_menu(update, context)
        return

    ok, out = run_doctl(
        key.token,
        ["compute", "droplet", "list", "--format", "ID,Name,Region,Status,PublicIPv4", "--no-header"],
    )
    if not ok:
        await update.effective_message.reply_text(f"Gagal ambil droplet:\n`{out}`", parse_mode="Markdown")
        return

    if not out.strip():
        await update.effective_message.reply_text("Belum ada droplet.")
        return

    await update.effective_message.reply_text(f"Daftar droplet:\n```\n{out}\n```", parse_mode="Markdown")


def parse_droplet_lines(lines: str) -> list[dict[str, str]]:
    droplets = []
    for line in lines.splitlines():
        cols = line.split()
        if len(cols) < 4:
            continue
        droplets.append(
            {
                "id": cols[0],
                "name": cols[1],
                "status": cols[3],
            }
        )
    return droplets


def format_memory(memory_mb: int) -> str:
    if memory_mb >= 1024:
        return f"{memory_mb // 1024}GB"
    return f"{memory_mb}MB"


def get_available_regions(token: str) -> tuple[bool, list[dict[str, Any]] | str]:
    ok, payload = run_doctl_json(token, ["compute", "region", "list"])
    if not ok:
        return False, payload

    regions = []
    for item in payload:
        if item.get("available"):
            regions.append({"slug": item.get("slug", ""), "name": item.get("name", "")})
    regions.sort(key=lambda x: x["slug"])
    return True, regions


def get_available_sizes(token: str, region: str) -> tuple[bool, list[dict[str, Any]] | str]:
    ok, payload = run_doctl_json(token, ["compute", "size", "list"])
    if not ok:
        return False, payload

    sizes = []
    for item in payload:
        regions = item.get("regions") or []
        if item.get("available") and region in regions:
            sizes.append(
                {
                    "slug": item.get("slug", ""),
                    "memory": int(item.get("memory", 0)),
                    "vcpus": int(item.get("vcpus", 0)),
                    "disk": int(item.get("disk", 0)),
                }
            )
    sizes.sort(key=lambda x: (x["vcpus"], x["memory"], x["slug"]))
    return True, sizes


def build_regions_keyboard(regions: list[dict[str, Any]]) -> InlineKeyboardMarkup:
    rows = []
    row = []
    for idx, region in enumerate(regions):
        row.append(
            InlineKeyboardButton(
                f"{region['slug']} - {region['name']}",
                callback_data=f"create:region:{region['slug']}",
            )
        )
        if (idx + 1) % 2 == 0:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton("Batal", callback_data="create:cancel")])
    return InlineKeyboardMarkup(rows)


def build_sizes_keyboard(sizes: list[dict[str, Any]], page: int) -> InlineKeyboardMarkup:
    total = len(sizes)
    start = max(page, 0) * SIZE_PAGE_SIZE
    end = min(start + SIZE_PAGE_SIZE, total)
    current = sizes[start:end]

    rows = []
    for size in current:
        rows.append(
            [
                InlineKeyboardButton(
                    f"{size['slug']} | {size['vcpus']}vCPU {format_memory(size['memory'])} {size['disk']}GB",
                    callback_data=f"create:size:{size['slug']}",
                )
            ]
        )

    nav = []
    if start > 0:
        nav.append(InlineKeyboardButton("Prev", callback_data=f"create:size_page:{page - 1}"))
    if end < total:
        nav.append(InlineKeyboardButton("Next", callback_data=f"create:size_page:{page + 1}"))
    if nav:
        rows.append(nav)

    rows.append(
        [
            InlineKeyboardButton("Ganti Region", callback_data="create:back_region"),
            InlineKeyboardButton("Batal", callback_data="create:cancel"),
        ]
    )
    return InlineKeyboardMarkup(rows)


def get_available_images(token: str) -> tuple[bool, list[dict[str, str]] | str]:
    ok, payload = run_doctl_json(token, ["compute", "image", "list-distribution"])
    if not ok:
        return False, payload

    images = []
    seen = set()
    for item in payload:
        image_key = str(item.get("slug") or item.get("id") or "").strip()
        if not image_key or image_key in seen:
            continue
        if not item.get("public", True):
            continue
        seen.add(image_key)
        images.append(
            {
                "key": image_key,
                "distribution": str(item.get("distribution", "Other")),
                "name": str(item.get("name", image_key)),
            }
        )
    images.sort(key=lambda x: (x["distribution"], x["name"]))
    return True, images


def build_images_keyboard(images: list[dict[str, str]], page: int) -> InlineKeyboardMarkup:
    total = len(images)
    start = max(page, 0) * IMAGE_PAGE_SIZE
    end = min(start + IMAGE_PAGE_SIZE, total)
    current = images[start:end]

    rows = []
    for image in current:
        label = f"{image['distribution']} | {image['name']}"
        rows.append([InlineKeyboardButton(label[:64], callback_data=f"create:image:{image['key']}")])

    nav = []
    if start > 0:
        nav.append(InlineKeyboardButton("Prev", callback_data=f"create:image_page:{page - 1}"))
    if end < total:
        nav.append(InlineKeyboardButton("Next", callback_data=f"create:image_page:{page + 1}"))
    if nav:
        rows.append(nav)

    rows.append(
        [
            InlineKeyboardButton("Ganti Size", callback_data="create:back_size"),
            InlineKeyboardButton("Batal", callback_data="create:cancel"),
        ]
    )
    return InlineKeyboardMarkup(rows)


async def prompt_region_selection(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    key = get_active_key(context)
    if not key:
        await show_start_menu(update, context)
        return

    ok, regions_or_err = get_available_regions(key.token)
    if not ok:
        await update.effective_message.reply_text(f"Gagal ambil region:\n{regions_or_err}")
        return

    regions = regions_or_err
    if not regions:
        await update.effective_message.reply_text("Tidak ada region tersedia.")
        return

    await update.effective_message.reply_text(
        "Pilih region untuk droplet baru:",
        reply_markup=build_regions_keyboard(regions),
    )


async def prompt_size_selection(update: Update, context: ContextTypes.DEFAULT_TYPE, page: int = 0) -> None:
    key = get_active_key(context)
    draft = context.user_data.get(CREATE_DRAFT) or {}
    region = draft.get("region")
    if not key or not region:
        await show_management_menu(update, context, note="Session create droplet tidak ditemukan.")
        return

    ok, sizes_or_err = get_available_sizes(key.token, region)
    if not ok:
        if update.callback_query:
            await update.callback_query.edit_message_text(f"Gagal ambil size:\n{sizes_or_err}")
        else:
            await update.effective_message.reply_text(f"Gagal ambil size:\n{sizes_or_err}")
        return

    sizes = sizes_or_err
    if not sizes:
        text = f"Tidak ada size tersedia di region `{region}`."
        if update.callback_query:
            await update.callback_query.edit_message_text(text, parse_mode="Markdown")
        else:
            await update.effective_message.reply_text(text, parse_mode="Markdown")
        return

    page_count = max((len(sizes) - 1) // SIZE_PAGE_SIZE, 0)
    page = max(min(page, page_count), 0)
    header = f"Pilih spek (size) untuk region `{region}`. Halaman {page + 1}/{page_count + 1}"
    keyboard = build_sizes_keyboard(sizes, page)

    if update.callback_query:
        await update.callback_query.edit_message_text(header, parse_mode="Markdown", reply_markup=keyboard)
    else:
        await update.effective_message.reply_text(header, parse_mode="Markdown", reply_markup=keyboard)


async def prompt_image_selection(update: Update, context: ContextTypes.DEFAULT_TYPE, page: int = 0) -> None:
    key = get_active_key(context)
    if not key:
        await show_start_menu(update, context)
        return

    ok, images_or_err = get_available_images(key.token)
    if not ok:
        if update.callback_query:
            await update.callback_query.edit_message_text(f"Gagal ambil image:\n{images_or_err}")
        else:
            await update.effective_message.reply_text(f"Gagal ambil image:\n{images_or_err}")
        return

    images = images_or_err
    if not images:
        text = "Tidak ada image publik yang tersedia."
        if update.callback_query:
            await update.callback_query.edit_message_text(text)
        else:
            await update.effective_message.reply_text(text)
        return

    page_count = max((len(images) - 1) // IMAGE_PAGE_SIZE, 0)
    page = max(min(page, page_count), 0)
    header = f"Pilih image/OS. Halaman {page + 1}/{page_count + 1}"
    keyboard = build_images_keyboard(images, page)
    if update.callback_query:
        await update.callback_query.edit_message_text(header, reply_markup=keyboard)
    else:
        await update.effective_message.reply_text(header, reply_markup=keyboard)


async def show_billing_balance(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    key = get_active_key(context)
    if not key:
        await show_start_menu(update, context)
        return

    ok, payload = run_doctl_json(key.token, ["balance", "get"])
    if ok and isinstance(payload, list) and payload:
        data = payload[0]
        mtd_balance = data.get("month_to_date_balance", data.get("monthToDateBalance", "-"))
        mtd_usage = data.get("month_to_date_usage", data.get("monthToDateUsage", "-"))
        account_balance = data.get("account_balance", data.get("accountBalance", "-"))
        generated = data.get("generated_at", data.get("generatedAt", "-"))
        text = (
            "Billing DigitalOcean\n"
            f"- Month to date balance: {mtd_balance}\n"
            f"- Month to date usage: {mtd_usage}\n"
            f"- Account balance (sisa kredit): {account_balance}\n"
            f"- Generated at: {generated}"
        )
        await update.effective_message.reply_text(text)
        return

    ok2, out = run_doctl(key.token, ["balance", "get"])
    if not ok2:
        await update.effective_message.reply_text(f"Gagal ambil billing:\n{out}")
        return
    await update.effective_message.reply_text(f"Billing DigitalOcean:\n{out}")


async def pick_droplet_action(update: Update, context: ContextTypes.DEFAULT_TYPE, action: str, title: str) -> None:
    key = get_active_key(context)
    if not key:
        await show_start_menu(update, context)
        return

    ok, out = run_doctl(
        key.token,
        ["compute", "droplet", "list", "--format", "ID,Name,Region,Status", "--no-header"],
    )
    if not ok:
        await update.callback_query.edit_message_text(f"Gagal ambil droplet:\n{out}")
        return

    droplets = parse_droplet_lines(out)
    if not droplets:
        await update.callback_query.edit_message_text("Belum ada droplet.")
        return

    buttons = []
    for d in droplets:
        buttons.append(
            [
                InlineKeyboardButton(
                    f"{d['name']} ({d['status']})",
                    callback_data=f"do:{action}:{d['id']}",
                )
            ]
        )
    buttons.append([InlineKeyboardButton("Kembali", callback_data="menu:back")])

    await update.callback_query.edit_message_text(title, reply_markup=InlineKeyboardMarkup(buttons))


async def execute_droplet_action(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    action: str,
    droplet_id: str,
) -> None:
    key = get_active_key(context)
    if not key:
        await show_start_menu(update, context)
        return

    cmd_map = {
        "reboot": ["compute", "droplet-action", "reboot", droplet_id],
        "poweroff": ["compute", "droplet-action", "power-off", droplet_id],
        "delete": ["compute", "droplet", "delete", droplet_id, "--force"],
    }
    cmd = cmd_map.get(action)
    if not cmd:
        await update.callback_query.answer("Action tidak dikenal", show_alert=True)
        return

    ok, out = run_doctl(key.token, cmd)
    if not ok:
        await update.callback_query.edit_message_text(f"Gagal menjalankan aksi:\n{out}")
        return

    await show_management_menu(
        update,
        context,
        note=f"Berhasil `{action}` droplet `{droplet_id}`.\n{out or 'OK'}",
    )


async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update):
        return
    query = update.callback_query
    await query.answer()
    data = query.data or ""

    if data.startswith("use:"):
        key_id = data.split(":", 1)[1]
        context.user_data[ACTIVE_KEY_ID] = key_id
        context.user_data[STATE] = None
        await show_management_menu(update, context, note="API key berhasil dipilih.")
        return

    if data == "add:key":
        context.user_data[STATE] = PENDING_TOKEN
        await query.edit_message_text(
            "Kirim API key DigitalOcean baru.\n"
            "Contoh format: `dop_v1_xxxxxxxxx`",
            parse_mode="Markdown",
        )
        return

    if data == "menu:switch":
        await show_start_menu(update, context)
        return

    if data == "menu:back":
        await show_management_menu(update, context)
        return

    if data == "menu:list":
        await list_droplets(update, context)
        await show_management_menu(update, context)
        return

    if data == "menu:billing":
        await show_billing_balance(update, context)
        await show_management_menu(update, context)
        return

    if data == "menu:reboot":
        await pick_droplet_action(update, context, "reboot", "Pilih droplet untuk reboot:")
        return

    if data == "menu:poweroff":
        await pick_droplet_action(update, context, "poweroff", "Pilih droplet untuk power-off:")
        return

    if data == "menu:delete":
        await pick_droplet_action(update, context, "delete", "Pilih droplet untuk delete:")
        return

    if data == "menu:create":
        context.user_data[STATE] = PENDING_CREATE_NAME
        context.user_data.pop(CREATE_DRAFT, None)
        await query.edit_message_text(
            "Kirim nama droplet baru.\n"
            "Setelah itu bot akan minta pilih region dan spek yang tersedia.",
            parse_mode="Markdown",
        )
        return

    if data == "create:cancel":
        context.user_data[STATE] = None
        context.user_data.pop(CREATE_DRAFT, None)
        await show_management_menu(update, context, note="Create droplet dibatalkan.")
        return

    if data == "create:back_region":
        key = get_active_key(context)
        if not key:
            await show_start_menu(update, context)
            return
        ok, regions_or_err = get_available_regions(key.token)
        if not ok:
            await query.edit_message_text(f"Gagal ambil region:\n{regions_or_err}")
            return
        await query.edit_message_text(
            "Pilih region untuk droplet baru:",
            reply_markup=build_regions_keyboard(regions_or_err),
        )
        return

    if data == "create:back_size":
        await prompt_size_selection(update, context, page=0)
        return

    if data.startswith("create:region:"):
        slug = data.split(":", 2)[2]
        draft = context.user_data.get(CREATE_DRAFT) or {}
        draft["region"] = slug
        context.user_data[CREATE_DRAFT] = draft
        await prompt_size_selection(update, context, page=0)
        return

    if data.startswith("create:size_page:"):
        try:
            page = int(data.split(":", 2)[2])
        except ValueError:
            await query.answer("Halaman size tidak valid.", show_alert=True)
            return
        await prompt_size_selection(update, context, page=page)
        return

    if data.startswith("create:size:"):
        size = data.split(":", 2)[2]
        draft = context.user_data.get(CREATE_DRAFT) or {}
        if not (draft.get("name") and draft.get("region")):
            await show_management_menu(update, context, note="Session create droplet sudah expired.")
            return
        draft["size"] = size
        context.user_data[CREATE_DRAFT] = draft
        await prompt_image_selection(update, context, page=0)
        return

    if data.startswith("create:image_page:"):
        try:
            page = int(data.split(":", 2)[2])
        except ValueError:
            await query.answer("Halaman image tidak valid.", show_alert=True)
            return
        await prompt_image_selection(update, context, page=page)
        return

    if data.startswith("create:image:"):
        image = data.split(":", 2)[2]
        draft = context.user_data.get(CREATE_DRAFT) or {}
        name = draft.get("name")
        region = draft.get("region")
        size = draft.get("size")
        key = get_active_key(context)
        if not (name and region and size and key):
            await show_management_menu(update, context, note="Session create droplet sudah expired.")
            return

        ok, out = run_doctl(
            key.token,
            [
                "compute",
                "droplet",
                "create",
                name,
                "--region",
                region,
                "--size",
                size,
                "--image",
                image,
                "--wait",
                "--format",
                "ID,Name,Status,PublicIPv4",
                "--no-header",
            ],
        )
        context.user_data[STATE] = None
        context.user_data.pop(CREATE_DRAFT, None)
        if not ok:
            await query.edit_message_text(f"Gagal create droplet:\n{out}")
            await show_management_menu(update, context)
            return
        await show_management_menu(
            update,
            context,
            note=f"Droplet berhasil dibuat:\n{out}\n(region={region}, size={size}, image={image})",
        )
        return

    if data.startswith("do:"):
        _, action, droplet_id = data.split(":", 2)
        await execute_droplet_action(update, context, action, droplet_id)
        return


async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await ensure_authorized(update):
        return
    text = (update.message.text or "").strip()
    state = context.user_data.get(STATE)

    if state == PENDING_TOKEN:
        if len(text) < 20:
            await update.message.reply_text("API key terlihat tidak valid. Coba lagi.")
            return

        keys = load_keys()
        new_key = ApiKey(
            id=str(uuid.uuid4()),
            label=f"key-{len(keys)+1}",
            token=text,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        keys.append(new_key)
        save_keys(keys)

        context.user_data[ACTIVE_KEY_ID] = new_key.id
        context.user_data[STATE] = None
        await show_management_menu(update, context, note="API key baru disimpan & diaktifkan.")
        return

    if state == PENDING_CREATE_NAME:
        name = "-".join(text.lower().split())
        name = "".join(ch for ch in name if ch.isalnum() or ch == "-").strip("-")
        if not name:
            await update.message.reply_text("Nama droplet tidak valid. Coba lagi.")
            return

        context.user_data[STATE] = None
        context.user_data[CREATE_DRAFT] = {
            "name": name,
        }
        await prompt_region_selection(update, context)
        return

    await update.message.reply_text(
        "Gunakan /start untuk pilih API key dulu, lalu pilih aksi dari menu."
    )


def main() -> None:
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not bot_token:
        raise RuntimeError("Set env TELEGRAM_BOT_TOKEN terlebih dahulu.")

    ensure_data_file()

    app = Application.builder().token(bot_token).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("apikey", apikey))
    app.add_handler(CommandHandler("menu", menu))
    app.add_handler(CommandHandler("billing", billing))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))

    logger.info("Bot running...")
    app.run_polling(close_loop=False)


if __name__ == "__main__":
    main()
