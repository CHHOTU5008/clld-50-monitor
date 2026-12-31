import asyncio
import io
import json
import os
import re
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from playwright.async_api import async_playwright

ASSETS = [
    "XAU", "XAG",
    "BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "AVAX", "LINK", "DOT",
    "LTC", "BCH", "UNI", "ATOM", "NEAR", "APT", "ARB", "OP", "SUI", "SEI",
    "INJ", "TIA", "FIL", "ETC", "AAVE", "MKR", "RUNE", "SAND", "GALA", "TRX",
    "TON", "SHIB", "PEPE", "WIF", "BONK", "FET", "RENDER", "GRT", "ALGO", "VET",
    "ICP", "HBAR", "STX", "IMX", "LDO", "CRV", "DYDX", "GMX", "JUP", "PYTH",
]

DISPLAY_NAMES = {"XAU": "GOLD (XAU)", "XAG": "SILVER (XAG)"}
STATE_FILE = Path("early_state.json")
BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
IST = timezone(timedelta(hours=5, minutes=30))
MAX_MAGNET_DIST_PCT = 1.0
MIN_MAGNET_STRENGTH = 150


def get_font(size: int, bold: bool = False):
    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for p in paths:
        if os.path.exists(p):
            return ImageFont.truetype(p, size=size)
    return ImageFont.load_default()


def generate_alert_card(is_bullish: bool, coin: str, curr: dict, prev_ch: int, now_ist: str) -> bytes:
    width, height = 820, 480
    label_name = DISPLAY_NAMES.get(coin, f"{coin}USDT")
    if is_bullish:
        bg_color, border_color = (6, 44, 26), (0, 230, 118)
        badge_bg, badge_text = (0, 200, 95), (5, 25, 14)
        card_bg, card_border = (12, 68, 41), (24, 120, 74)
        accent_color, title_text = (105, 255, 175), "BULLISH TURN"
        mag_lbl, mag_val = "LONG MAGNET ZONE", f"{curr['long_zone']} (-{curr['long_dist']}%)"
        str_val = f"Strength: {curr['long_str']}"
        ch_str = f"{prev_ch} -> +{curr['change_1h']}"
    else:
        bg_color, border_color = (52, 10, 18), (255, 59, 92)
        badge_bg, badge_text = (245, 45, 78), (255, 255, 255)
        card_bg, card_border = (82, 18, 30), (145, 34, 54)
        accent_color, title_text = (255, 145, 162), "BEARISH TURN"
        mag_lbl, mag_val = "SHORT MAGNET ZONE", f"{curr['short_zone']} (+{curr['short_dist']}%)"
        str_val = f"Strength: {curr['short_str']}"
        ch_str = f"{prev_ch:+d} -> {curr['change_1h']}"

    img = Image.new("RGB", (width, height), color=bg_color)
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([(10, 10), (width - 10, height - 10)], radius=24, outline=border_color, width=4)

    f_coin = get_font(36 if len(label_name) > 9 else 42, bold=True)
    f_title = get_font(30, bold=True)
    f_sub = get_font(19, bold=False)
    f_lbl = get_font(17, bold=True)
    f_val = get_font(22, bold=True)

    bbox = draw.textbbox((0, 0), f" {label_name} ", font=f_coin)
    coin_w = (bbox[2] - bbox[0]) + 32
    draw.rounded_rectangle([(32, 28), (32 + coin_w, 92)], radius=16, fill=badge_bg)
    draw.text((48, 38), label_name, font=f_coin, fill=badge_text)
    draw.text((width - 330, 30), title_text, font=f_title, fill=border_color)
    draw.text((width - 330, 68), f"7D - 3m | {now_ist}", font=f_sub, fill=(225, 235, 230))

    boxes = [
        (32, 118, 398, 270, "LAST PRICE", f"${curr['price']}", "Rule #2 + #3 Triggered"),
        (422, 118, 788, 270, mag_lbl, mag_val, str_val),
        (32, 290, 398, 442, "CLLD DELTA", f"{curr['clld']:+d}", "Cumulative Levels"),
        (422, 290, 788, 442, "1H CHANGE FLIP", ch_str, "Momentum Reversal"),
    ]
    for x1, y1, x2, y2, lbl, val, sub in boxes:
        draw.rounded_rectangle([(x1, y1), (x2, y2)], radius=18, fill=card_bg, outline=card_border, width=2)
        draw.text((x1 + 20, y1 + 16), lbl, font=f_lbl, fill=accent_color)
        draw.text((x1 + 20, y1 + 54), val, font=f_val, fill=(255, 255, 255))
        draw.text((x1 + 20, y1 + 104), sub, font=f_sub, fill=(210, 220, 215))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def send_telegram_photo(image_bytes: bytes, caption_html: str) -> None:
    host = "api." + "telegram.org"
    url = f"https://{host}/bot{BOT_TOKEN}/sendPhoto"
    boundary = f"----Boundary{uuid.uuid4().hex}"
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="chat_id"\r\n\r\n{CHAT_ID}\r\n'.encode("utf-8"),
        f'--{boundary}\r\nContent-Disposition: form-data; name="parse_mode"\r\n\r\nHTML\r\n'.encode("utf-8"),
        f'--{boundary}\r\nContent-Disposition: form-data; name="caption"\r\n\r\n{caption_html}\r\n'.encode("utf-8"),
        f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="alert.png"\r\nContent-Type: image/png\r\n\r\n'.encode("utf-8")
        + image_bytes
        + f"\r\n--{boundary}--\r\n".encode("utf-8"),
    ]
    req = urllib.request.Request(url, data=b"".join(parts), headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            print(f"TELEGRAM_SUCCESS: HTTP {resp.status}")
    except Exception as exc:
        print(f"TELEGRAM_ERROR: {exc}")


def clean_num(val_str: str) -> float:
    return float(val_str.replace("−", "-").replace("–", "-").replace(",", "").replace("%", "").strip())


def parse_cards(page_text: str):
    try:
        price_m = re.search(r"Last price\s*([\d,\.]+)", page_text, re.IGNORECASE)
        short_m = re.search(r"Nearest short magnet zone\s*([\d,\.]+\s*[–-]\s*[\d,\.]+)\s*([+\-−]?[\d\.]+%)\s*·\s*Strength\s*(\d+)", page_text, re.IGNORECASE)
        long_m = re.search(r"Nearest long magnet zone\s*([\d,\.]+\s*[–-]\s*[\d,\.]+)\s*([+\-−]?[\d\.]+%)\s*·\s*Strength\s*(\d+)", page_text, re.IGNORECASE)
        clld_m = re.search(r"Cumulative Liquidation Levels Delta\s*([+\-−]?[\d,]+).*?1h change\s*([+\-−]?[\d,]+)", page_text, re.IGNORECASE | re.DOTALL)
        if not (price_m and short_m and long_m and clld_m):
            return None
        return {
            "price": price_m.group(1).strip(),
            "short_zone": short_m.group(1).strip(),
            "short_dist": abs(clean_num(short_m.group(2))),
            "short_str": int(short_m.group(3)),
            "long_zone": long_m.group(1).strip(),
            "long_dist": abs(clean_num(long_m.group(2))),
            "long_str": int(long_m.group(3)),
            "clld": int(clean_num(clld_m.group(1))),
            "change_1h": int(clean_num(clld_m.group(2))),
        }
    except Exception:
        return None


async def check_coin(semaphore: asyncio.Semaphore, context, coin: str):
    cg_host = "www." + "coinglass.com"
    url = f"https://{cg_host}/liquidation-levels/{coin}"
    async with semaphore:
        page = await context.new_page()
        await page.route("**/*", lambda r: r.abort() if r.request.resource_type in ["image", "media", "font", "stylesheet"] else r.continue_())
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=18000)
            await page.wait_for_timeout(1200)
            btn_7d = page.get_by_text("7D - 3m", exact=True)
            if await btn_7d.count() > 0:
                await btn_7d.first.click()
                await page.wait_for_timeout(1500)
            return coin, parse_cards(await page.inner_text("body"))
        except Exception:
            return coin, None
        finally:
            await page.close()


async def main() -> None:
    state = json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.exists() else {}
    photo_alerts = []
    parsed_count = 0
    now_ist = datetime.now(IST).strftime("%m-%d %H:%M IST")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 800},
        )
        semaphore = asyncio.Semaphore(8)
        results = await asyncio.gather(*[check_coin(semaphore, context, c) for c in ASSETS])
        await browser.close()

    for coin, curr in results:
        if not curr:
            continue
        parsed_count += 1
        prev = state.get(coin)
        signal_type = None
        label_name = DISPLAY_NAMES.get(coin, f"{coin}USDT")
        if prev is not None:
            prev_ch, curr_ch = prev.get("change_1h", 0), curr["change_1h"]
            last_alert = prev.get("last_alert_type")
            if curr["long_dist"] <= MAX_MAGNET_DIST_PCT and curr["long_str"] >= MIN_MAGNET_STRENGTH and prev_ch <= 0 and curr_ch > 0 and last_alert != "EARLY_BULLISH":
                signal_type = "EARLY_BULLISH"
                img = generate_alert_card(True, coin, curr, prev_ch, now_ist)
                cap = f"🟢 <b>BULLISH TURN — <code>{label_name}</code></b> (7D-3m)\n💰 Price: <code>${curr['price']}</code> | 🧲 Long Magnet: <code>{curr['long_zone']}</code> (-{curr['long_dist']}%)"
                photo_alerts.append((img, cap))
            elif curr["short_dist"] <= MAX_MAGNET_DIST_PCT and curr["short_str"] >= MIN_MAGNET_STRENGTH and prev_ch >= 0 and curr_ch < 0 and last_alert != "EARLY_BEARISH":
                signal_type = "EARLY_BEARISH"
                img = generate_alert_card(False, coin, curr, prev_ch, now_ist)
                cap = f"🔴 <b>BEARISH TURN — <code>{label_name}</code></b> (7D-3m)\n💰 Price: <code>${curr['price']}</code> | 🧲 Short Magnet: <code>{curr['short_zone']}</code> (+{curr['short_dist']}%)"
                photo_alerts.append((img, cap))
        curr["last_alert_type"] = signal_type if signal_type else (prev.get("last_alert_type") if prev else None)
        state[coin] = curr

    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")
