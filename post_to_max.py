#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MAX Poster: проверенные прокси-ключи → MAX-канал «Доступ к интернету».

Источник тот же, что у Telegram-каналов (приватный/публичный):
checked/latest/verified.txt + список подписок vpn-checker-backend.
Формат: один пост — обложка + текст + файл verified.txt + кнопки подписок.
Каденция: раз в сутки (MAX_INTERVAL_H, по умолчанию 23 ч), состояние
в results/last_post_max.json.
"""

import os
import sys
import json
import time
from datetime import datetime, timezone

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

MAX_API = "https://platform-api.max.ru"
DRY_RUN = os.environ.get("MAX_DRY_RUN", "0") == "1"
FORCE = os.environ.get("MAX_FORCE", "0") == "1"

BOT_TOKEN = os.environ.get("MAX_BOT_TOKEN")
CHANNEL_ID = os.environ.get("MAX_CHANNEL_ID", "-77871702797802")
INTERVAL_H = float(os.environ.get("MAX_INTERVAL_H", "23"))

WORK_DIR = os.path.dirname(os.path.abspath(__file__))
RESULTS_FOLDER = os.path.join(WORK_DIR, "results")
STATE_FILE = os.path.join(RESULTS_FOLDER, "last_post_max.json")
CHECKED_FOLDER = os.path.join(WORK_DIR, "checked", "latest")
VERIFIED_FILE = os.path.join(CHECKED_FOLDER, "verified.txt")

COVER = os.path.join(WORK_DIR, "cover_public.jpg")
if not os.path.exists(COVER):
    COVER = os.path.join(WORK_DIR, "cover_private.jpg")
if not os.path.exists(COVER):
    COVER = None

SUB_URL = "https://raw.githubusercontent.com/kort0881/vpn-checker-backend/main/checked/subscriptions_list.txt"

session = requests.Session()
_retry = Retry(total=3, backoff_factor=1, status_forcelist=[500, 502, 503, 504])
_adapter = HTTPAdapter(max_retries=_retry)
session.mount("http://", _adapter)
session.mount("https://", _adapter)


# ==================== STATE ====================
def should_post() -> bool:
    if FORCE:
        print("MAX: FORCE=1 — пост без проверки интервала")
        return True
    if not os.path.exists(STATE_FILE):
        print("MAX: состояния нет — пост")
        return True
    try:
        last = json.load(open(STATE_FILE))["timestamp"]
        dt = datetime.fromisoformat(last.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        diff_h = (datetime.now(timezone.utc) - dt).total_seconds() / 3600.0
    except Exception as e:
        print(f"MAX: состояние не читается ({e}) — пост")
        return True
    if diff_h >= INTERVAL_H:
        print(f"MAX: {diff_h:.1f}ч назад (>= {INTERVAL_H}ч) → пост")
        return True
    print(f"MAX: {diff_h:.1f}ч назад (< {INTERVAL_H}ч) → пропуск")
    return False


def save_state():
    os.makedirs(RESULTS_FOLDER, exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump({"timestamp": datetime.now(timezone.utc).isoformat()}, f, indent=2)
    print(f"📝 MAX state: {STATE_FILE}")


# ==================== LOAD ====================
def load_verified():
    if not os.path.exists(VERIFIED_FILE):
        print(f"❌ MAX: {VERIFIED_FILE} не найден")
        return []
    keys = []
    with open(VERIFIED_FILE, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                keys.append(line)
    return keys


def load_sub_buttons():
    try:
        r = session.get(SUB_URL, timeout=20)
        if r.status_code != 200:
            print(f"⚠️ MAX: subscriptions HTTP {r.status_code}")
            return []
        text = r.text
    except Exception as e:
        print(f"⚠️ MAX: subscriptions error: {e}")
        return []
    buttons = []
    in_black = False
    for line in text.strip().split("\n"):
        line = line.strip()
        if not line:
            continue
        if line.startswith("==="):
            in_black = ("BLACK" in line) or ("⚠️" in line)
            continue
        if in_black:
            continue
        if line.startswith("http"):
            name = line.split("/")[-1].split("?")[0].replace(".txt", "")
            if len(name) > 28:
                name = name[:28] + "..."
            buttons.append({"type": "link", "text": f"📥 {name}", "url": line})
    return buttons[:10]


def build_caption(num_keys: int) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    return (
        "🔥 <b>Проверенные прокси-ключи</b>\n\n"
        f"📅 <code>{ts} UTC</code>\n"
        f"📦 В файле: <b>{num_keys}</b>\n"
        "✅ TCP → Xray → 5/7 категорий → Reconnect\n\n"
        "📡 VLESS | VMess | Trojan | SS\n\n"
        "⚠️ Материал собран из открытых источников сети Интернет, "
        "предоставляется в ознакомительных целях.\n"
        "Клиенты: v2rayNG · Clash · Hiddify · Shadowrocket"
    )


# ==================== MAX API ====================
def api_headers():
    return {"Authorization": BOT_TOKEN}


def upload_media(kind: str, path: str):
    """Загружает файл в MAX, возвращает token вложения."""
    r = session.post(f"{MAX_API}/uploads?type={kind}", headers=api_headers(), timeout=30)
    if r.status_code != 200:
        raise RuntimeError(f"uploads?type={kind}: HTTP {r.status_code} {r.text[:200]}")
    url = r.json()["url"]
    # upload-хост MAX отбивает 403 multipart с Content-Type text/plain (requests
    # подставляет его для .txt) — тип задаём явно
    mime = "image/jpeg" if kind == "image" else "application/octet-stream"
    with open(path, "rb") as fh:
        r2 = session.post(
            url,
            headers=api_headers(),
            files={"data": (os.path.basename(path), fh, mime)},
            timeout=120,
        )
    if r2.status_code != 200:
        raise RuntimeError(f"upload {kind}: HTTP {r2.status_code} {r2.text[:200]}")
    data = r2.json()
    if "photos" in data:  # image
        token = data["photos"]["0"]["token"]
    elif "token" in data:
        token = data["token"]
    else:
        raise RuntimeError(f"upload {kind}: неизвестный ответ {str(data)[:200]}")
    print(f"⬆️ MAX upload {kind} ok: {os.path.basename(path)}")
    return token


def send_message(text: str, attachments):
    payload = {"text": text, "format": "html"}
    if attachments:
        payload["attachments"] = attachments
    last_err = ""
    for attempt in range(1, 6):
        r = session.post(
            f"{MAX_API}/messages",
            params={"chat_id": CHANNEL_ID, "disable_link_preview": "true"},
            headers={**api_headers(), "Content-Type": "application/json"},
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            timeout=60,
        )
        if r.status_code == 200:
            return r.json()
        last_err = f"HTTP {r.status_code} {r.text[:300]}"
        if "attachment.not.ready" in r.text or r.status_code >= 500:
            # MAX обрабатывает файл асинхронно: ждём с нарастающим интервалом
            wait = 10 * attempt if "attachment.not.ready" in r.text else 5 * attempt
            print(f"⚠️ MAX send попытка {attempt}/5: {last_err} -> ждём {wait}с")
            time.sleep(wait)
            continue
        break
    raise RuntimeError(f"MAX send failed: {last_err}")


def main():
    if not BOT_TOKEN:
        print("❌ MAX: MAX_BOT_TOKEN не задан")
        return 1
    if not CHANNEL_ID:
        print("❌ MAX: MAX_CHANNEL_ID не задан")
        return 1

    print("=" * 60)
    print("  MAX Key Poster")
    print(f"  Channel: {CHANNEL_ID}")
    print(f"  Source : {VERIFIED_FILE}")
    print(f"  Cover  : {COVER or 'NO COVER'}")
    print(f"  DryRun : {DRY_RUN}")
    print("=" * 60)

    if not should_post():
        return 0

    keys = load_verified()
    if not keys:
        print("❌ MAX: нет ключей — пропускаем")
        return 0
    print(f"✅ Ключей: {len(keys)}")

    buttons = load_sub_buttons()
    print(f"✅ Кнопок подписок: {len(buttons)}")

    caption = build_caption(len(keys))

    if DRY_RUN:
        print("\n[DRY_RUN] Caption:\n" + caption)
        print(f"[DRY_RUN] buttons: {[b['text'] for b in buttons]}")
        return 0

    attachments = []
    if COVER:
        try:
            img_token = upload_media("image", COVER)
            attachments.append({"type": "image", "payload": {"token": img_token}})
        except Exception as e:
            print(f"⚠️ MAX: обложка не загрузилась: {e}")

    # MAX не принимает image и file в одном сообщении («only one file attachment»),
    # поэтому файл ключей идёт следующим постом, как документ в TG
    file_token = None
    try:
        file_token = upload_media("file", VERIFIED_FILE)
    except Exception as e:
        print(f"⚠️ MAX: файл не загрузился: {e}")

    if buttons:
        rows, row = [], []
        for b in buttons:
            row.append(b)
            if len(row) == 2:
                rows.append(row)
                row = []
        if row:
            rows.append(row)
        attachments.append({"type": "inline_keyboard", "payload": {"buttons": rows}})

    try:
        resp = send_message(caption, attachments)
    except Exception as e:
        print(f"❌ MAX: {e}")
        return 1

    msg = resp.get("message", {})
    print(f"✅ ОПУБЛИКОВАНО в MAX: mid={msg.get('body', {}).get('mid')} url={msg.get('url')}")

    if file_token:
        try:
            fresp = send_message(
                f"📎 <b>verified.txt</b> — все проверенные ключи ({len(keys)})",
                [{"type": "file", "payload": {"token": file_token}}],
            )
            fmsg = fresp.get("message", {})
            print(f"✅ ФАЙЛ в MAX: mid={fmsg.get('body', {}).get('mid')}")
        except Exception as e:
            print(f"⚠️ MAX: файл не отправился: {e}")
    save_state()
    print("✅ Готово")
    return 0


if __name__ == "__main__":
    sys.exit(main())
