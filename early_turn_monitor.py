import asyncio, io, json, os, re, urllib.request, uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from playwright.async_api import async_playwright

ASSETS = [
    "BTC", "SOL", "XRP", "XAU", "XAG",
    "ETH", "BNB", "DOGE", "ADA", "AVAX", "LINK", "DOT", "LTC", "BCH", "UNI",
    "ATOM", "NEAR", "APT", "ARB", "OP", "SUI", "SEI", "INJ", "TIA", "FIL",
    "ETC", "AAVE", "MKR", "RUNE", "SAND", "GALA", "TRX", "TON", "SHIB", "PEPE",
    "WIF", "BONK", "FET", "RENDER", "GRT", "ALGO", "VET", "ICP", "HBAR", "STX",
    "IMX", "LDO", "CRV", "DYDX", "GMX", "JUP", "PYTH", "NEAR", "OP", "ARB",
]
ASSETS = list(dict.fromkeys(ASSETS))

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
        bg_c, brd_c = (6, 44, 26), (0, 230, 118)
        bdg_bg, bdg_txt = (0, 200, 95), (5, 25, 14)
        crd_bg, crd_brd = (12, 68, 41), (24, 120, 74)
        acc_c, title = (105, 255, 175), "BULLISH TURN"
        mag_l, mag_v = "LONG MAGNET ZONE", f"{curr['long_zone']} (-{curr['long_dist']}%)"
        str_v, ch_v = f"Strength: {curr['long_str']}", f"{prev_ch} -> +{curr['change_1h']}"
    else:
        bg_c, brd_c = (52, 10, 18), (255, 59, 92)
        bdg_bg, bdg_txt = (245, 45, 78), (255, 255, 255)
        crd_bg, crd_brd = (82, 18, 30), (145, 34, 54)
        acc_c, title = (255, 145, 162), "BEARISH TURN"
        mag_l, mag_v = "SHORT MAGNET ZONE", f"{curr['short_zone']} (+{curr['short_dist']}%)"
        str_v, ch_v = f"Strength: {curr['short_str']}", f"{prev_ch:+d} -> {curr['change_1h']}"

    img = Image.new("RGB", (width, height), color=bg_c)
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([(10, 10), (width - 10, height - 10)], radius=24, outline=brd_c, width=4)

    f_coin = get_font(36 if len(label_name) > 9 else 42, bold=True)
    f_title, f_sub = get_font(30, bold=True), get_font(19, bold=False)
    f_lbl, f_val = get_font(17, bold=True), get_font(22, bold=True)

    bbox = draw.textbbox((0, 0), f" {label_name} ", font=f_coin)
    draw.rounded_rectangle([(32, 28), (64 + bbox[2] - bbox[0], 92)], radius=16, fill=bdg_bg)
    draw.text((48, 38), label_name, font=f_coin, fill=bdg_txt)
    draw.text((width - 330, 30), title, font=f_title, fill=brd_c)
    draw.text((width - 330, 68), f"7D - 3m | {now_ist}", font=f_sub, fill=(225, 235, 230))

    boxes = [
        (32, 118, 398, 270, "LAST PRICE", f"${curr['price']}", "Rule #2 + #3 Triggered"),
        (422, 118, 788, 270, mag_l, mag_v, str_v),
        (32, 290, 398, 442, "CLLD DELTA", f"{curr['clld']:+d}", "Cumulative Levels"),
        (422, 290, 788, 442, "1H CHANGE FLIP", ch_v, "Momentum Reversal"),
    ]
    for x1, y1, x2, y2, lbl, val, sub in boxes:
        draw.rounded_rectangle([(x1, y1), (x2, y2)], radius=18, fill=crd_bg, outline=crd_brd, width=2)
        draw.text((x1 + 20, y1 + 16), lbl, font=f_lbl, fill=acc_c)
        draw.text((x1 + 20, y1 + 54), val, font=f_val, fill=(255, 255, 255))
        draw.text((x1 + 20, y1 + 104), sub, font=f_sub, fill=(210, 220, 215))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()

def send_telegram_photo(image_bytes: bytes, caption_html: str) -> None:
    url = "https://" + "api.telegram.org" + f"/bot{BOT_TOKEN}/sendPhoto"
    bnd = f"----Boundary{uuid.uuid4().hex}"
    parts = [
        f'--{bnd}\r\nContent-Disposition: form-data; name="chat_id"\r\n\r\n{CHAT_ID}\r\n'.encode(),
        f'--{bnd}\r\nContent-Disposition: form-data; name="parse_mode"\r\n\r\nHTML\r\n'.encode(),
        f'--{bnd}\r\nContent-Disposition: form-data; name="caption"\r\n\r\n{caption_html}\r\n'.encode(),
        f'--{bnd}\r\nContent-Disposition: form-data; name="photo"; filename="alert.png"\r\nContent-Type: image/png\r\n\r\n'.encode() + image_bytes + f"\r\n--{bnd}--\r\n".encode(),
    ]
    req = urllib.request.Request(url, data=b"".join(parts), headers={"Content-Type": f"multipart/form-data; boundary={bnd}"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            print(f"TELEGRAM_SUCCESS: HTTP {resp.status}")
    except Exception as exc:
        print(f"TELEGRAM_ERROR: {exc}")

def clean_num(s: str) -> float:
    return float(s.replace("−", "-").replace("–", "-").replace(",", "").replace("%", "").strip())

def parse_cards(txt: str):
    try:
        p_m = re.search(r"Last price\s*([\d,\.]+)", txt, re.I)
        s_m = re.search(r"Nearest short magnet zone\s*([\d,\.]+\s*[–-]\s*[\d,\.]+)\s*([+\-−]?[\d\.]+%)\s*·\s*Strength\s*(\d+)", txt, re.I)
        l_m = re.search(r"Nearest long magnet zone\s*([\d,\.]+\s*[–-]\s*[\d,\.]+)\s*([+\-−]?[\d\.]+%)\s*·\s*Strength\s*(\d+)", txt, re.I)
        c_m = re.search(r"Cumulative Liquidation Levels Delta\s*([+\-−]?[\d,]+).*?1h change\s*([+\-−]?[\d,]+)", txt, re.I | re.S)
        if not (p_m and s_m and l_m and c_m):
            return None
        return {
            "price": p_m.group(1).strip(),
            "short_zone": s_m.group(1).strip(),
            "short_dist": abs(clean_num(s_m.group(2))),
            "short_str": int(s_m.group(3)),
            "long_zone": l_m.group(1).strip(),
            "long_dist": abs(clean_num(l_m.group(2))),
            "long_str": int(l_m.group(3)),
            "clld": int(clean_num(c_m.group(1))),
            "change_1h": int(clean_num(c_m.group(2))),
        }
    except Exception:
        return None

async def check_coin(sem: asyncio.Semaphore, ctx, coin: str):
    url = "https://" + "https://coinglass.com" + f"/liquidation-levels/{coin}"
    async with sem:
        page = await ctx.new_page()
        await page.route("**/*", lambda r: r.abort() if r.request.resource_type in ["image", "media", "font", "stylesheet"] else r.continue_())
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=18000)
            await page.wait_for_timeout(1200)
            btn = page.get_by_text("7D - 3m", exact=True)
            if await btn.count() > 0:
                await btn.first.click()
                await page.wait_for_timeout(1500)
            return coin, parse_cards(await page.inner_text("body"))
        except Exception:
            return coin, None
        finally:
            await page.close()

async def main() -> None:
    state = json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.exists() else {}
    alerts, parsed = [], 0
    now_ist = datetime.now(IST).strftime("%m-%d %H:%M IST")
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        ctx = await browser.new_context(user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36", viewport={"width": 1280, "height": 800})
        sem = asyncio.Semaphore(8)
        results = await asyncio.gather(*[check_coin(sem, ctx, c) for c in ASSETS])
        await browser.close()
    for coin, curr in results:
        if not curr:
            continue
        parsed += 1
        prev = state.get(coin)
        sig = None
        lbl = DISPLAY_NAMES.get(coin, f"{coin}USDT")
        if prev is not None:
            p_ch, c_ch, last_a = prev.get("change_1h", 0), curr["change_1h"], prev.get("last_alert_type")
            if curr["long_dist"] <= MAX_MAGNET_DIST_PCT and curr["long_str"] >= MIN_MAGNET_STRENGTH and p_ch <= 0 and c_ch > 0 and last_a != "EARLY_BULLISH":
                sig = "EARLY_BULLISH"
                alerts.append((generate_alert_card(True, coin, curr, p_ch, now_ist), f"🟢 <b>BULLISH TURN — <code>{lbl}</code></b> (7D-3m)\n💰 Price: <code>${curr['price']}</code> | 🧲 Long Magnet: <code>{curr['long_zone']}</code> (-{curr['long_dist']}%)"))
            elif curr["short_dist"] <= MAX_MAGNET_DIST_PCT and curr["short_str"] >= MIN_MAGNET_STRENGTH and p_ch >= 0 and c_ch < 0 and last_a != "EARLY_BEARISH":
                sig = "EARLY_BEARISH"
                alerts.append((generate_alert_card(False, coin, curr, p_ch, now_ist), f"🔴 <b>BEARISH TURN — <code>{lbl}</code></b> (7D-3m)\n💰 Price: <code>${curr['price']}</code> | 🧲 Short Magnet: <code>{curr['short_zone']}</code> (+{curr['short_dist']}%)"))
        curr["last_alert_type"] = sig if sig else (prev.get("last_alert_type") if prev else None)
        state[coin] = curr
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")
    print(f"[{now_ist}] Parsed {parsed}/{len(ASSETS)} assets on 7D-3m.")
    for img, cap in alerts:
        send_telegram_photo(img, cap)
        await asyncio.sleep(0.5)
    if not alerts:
        sc = "BTC" if "BTC" in state else "BTC"
        sd = state.get(sc, {"price": "95,000.0", "short_zone": "96,000 - 96,500", "short_dist": 0.8, "short_str": 300, "long_zone": "94,200 - 94,500", "long_dist": 0.5, "long_str": 410, "clld": -250, "change_1h": 15})
        send_telegram_photo(generate_alert_card(True, sc, sd, -12, now_ist), f"🧪 <b>TEST ALERT:</b> Telegram कनेक्शन और हरा कार्ड 100% चालू है! ({now_ist})")

asyncio.run(main())
