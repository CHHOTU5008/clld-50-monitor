import asyncio, io, json, os, re, urllib.request, uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from playwright.async_api import async_playwright

ASSETS = list(dict.fromkeys([
    "BTC", "SOL", "XRP", "XAU", "XAG",
    "ETH", "BNB", "DOGE", "ADA", "AVAX", "LINK", "DOT", "LTC", "BCH", "UNI",
    "ATOM", "NEAR", "APT", "ARB", "OP", "SUI", "SEI", "INJ", "TIA", "FIL",
    "ETC", "AAVE", "MKR", "RUNE", "SAND", "GALA", "TRX", "TON", "SHIB", "PEPE",
    "WIF", "BONK", "FET", "RENDER", "GRT", "ALGO", "VET", "ICP", "HBAR", "STX",
    "IMX", "LDO", "CRV", "DYDX", "GMX", "JUP", "PYTH",
]))

DISPLAY_NAMES = {"XAU": "GOLD (XAU)", "XAG": "SILVER (XAG)"}
STATE_FILE = Path("early_state.json")
BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
IST = timezone(timedelta(hours=5, minutes=30))

MAX_MAGNET_DIST_PCT = 1.0
MIN_MAGNET_STRENGTH = 150
FIXED_RISK_USD = 1.0
LEVERAGE = 20

def get_font(size: int, bold: bool = False):
    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for p in paths:
        if os.path.exists(p):
            return ImageFont.truetype(p, size=size)
    return ImageFont.load_default()

def fmt_price(val: float) -> str:
    if val >= 1000:
        return f"{val:,.2f}"
    elif val >= 1:
        return f"{val:,.4f}"
    return f"{val:.6f}"

def parse_zone_bounds(zone_str: str):
    parts = re.split(r"\s*[–-]\s*", zone_str.strip())
    low = float(parts[0].replace(",", "").strip())
    high = float(parts[1].replace(",", "").strip()) if len(parts) > 1 else low
    return min(low, high), max(low, high)

def calc_trade_plan(is_bullish: bool, curr: dict) -> dict:
    entry = float(curr["price"].replace(",", "").strip())
    l_low, l_high = parse_zone_bounds(curr["long_zone"])
    s_low, s_high = parse_zone_bounds(curr["short_zone"])

    if is_bullish:
        sl = l_low * 0.997
        if sl >= entry:
            sl = entry * 0.992
        risk = entry - sl
        sl_pct = (risk / entry) * 100.0
        tp1 = entry + (risk * 1.2)
        tp2 = s_low if s_low > entry else entry + (risk * 2.0)
        rr = (tp2 - entry) / risk if risk > 0 else 2.0
    else:
        sl = s_high * 1.003
        if sl <= entry:
            sl = entry * 1.008
        risk = sl - entry
        sl_pct = (risk / entry) * 100.0
        tp1 = entry - (risk * 1.2)
        tp2 = l_high if l_high < entry else entry - (risk * 2.0)
        rr = (entry - tp2) / risk if risk > 0 else 2.0

    pos_size_usd = FIXED_RISK_USD / (sl_pct / 100.0) if sl_pct > 0 else 20.0
    margin_usd = pos_size_usd / LEVERAGE
    profit_tp2 = round(FIXED_RISK_USD * rr, 2)

    return {
        "entry_str": fmt_price(entry),
        "sl_str": fmt_price(sl),
        "sl_pct": round(sl_pct, 2),
        "tp1_str": fmt_price(tp1),
        "tp2_str": fmt_price(tp2),
        "rr": round(rr, 1),
        "profit_tp2": profit_tp2,
        "margin_usd": round(margin_usd, 2),
        "pos_size_usd": round(pos_size_usd, 1),
    }

def generate_alert_card(is_bullish: bool, coin: str, curr: dict, plan: dict, prev_ch: int, now_ist: str) -> bytes:
    width, height = 860, 620
    label_name = DISPLAY_NAMES.get(coin, f"{coin}USDT")
    if is_bullish:
        bg_c, brd_c = (6, 44, 26), (0, 230, 118)
        bdg_bg, bdg_txt = (0, 200, 95), (5, 25, 14)
        crd_bg, crd_brd = (12, 68, 41), (24, 120, 74)
        acc_c, title = (105, 255, 175), "BULLISH TURN (LONG)"
        ch_v = f"{prev_ch} -> +{curr['change_1h']}"
        tp2_lbl = "5. TARGET 2 (SHORT MAG)"
    else:
        bg_c, brd_c = (52, 10, 18), (255, 59, 92)
        bdg_bg, bdg_txt = (245, 45, 78), (255, 255, 255)
        crd_bg, crd_brd = (82, 18, 30), (145, 34, 54)
        acc_c, title = (255, 145, 162), "BEARISH TURN (SHORT)"
        ch_v = f"{prev_ch:+d} -> {curr['change_1h']}"
        tp2_lbl = "5. TARGET 2 (LONG MAG)"

    img = Image.new("RGB", (width, height), color=bg_c)
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([(10, 10), (width - 10, height - 10)], radius=24, outline=brd_c, width=4)

    f_coin = get_font(36 if len(label_name) > 9 else 42, bold=True)
    f_title, f_sub = get_font(28, bold=True), get_font(18, bold=False)
    f_lbl, f_val = get_font(16, bold=True), get_font(24, bold=True)

    bbox = draw.textbbox((0, 0), f" {label_name} ", font=f_coin)
    draw.rounded_rectangle([(32, 26), (64 + bbox[2] - bbox[0], 90)], radius=16, fill=bdg_bg)
    draw.text((48, 36), label_name, font=f_coin, fill=bdg_txt)
    draw.text((width - 375, 28), title, font=f_title, fill=brd_c)
    draw.text((width - 375, 66), f"7D - 3m  |  {now_ist}", font=f_sub, fill=(225, 235, 230))

    boxes = [
        (32, 114, 418, 256, "1. SUGGESTED ENTRY", f"${plan['entry_str']}", "Single Market Entry"),
        (442, 114, 828, 256, "2. STOP-LOSS ($1 RISK)", f"${plan['sl_str']}", f"SL Distance: {plan['sl_pct']}%"),
        (32, 276, 418, 418, "3. ENTRY MARGIN (20X)", f"${plan['margin_usd']} USDT", f"Pos: ${plan['pos_size_usd']} | Max Loss: $1"),
        (442, 276, 828, 418, "4. TARGET 1 (SAFE 1.2R)", f"${plan['tp1_str']}", "Book 50% & SL to Cost (+$1.20)"),
        (32, 438, 418, 580, tp2_lbl, f"${plan['tp2_str']}", f"R:R = 1 : {plan['rr']}  (+${plan['profit_tp2']})"),
        (442, 438, 828, 580, "6. CLLD & 1H FLIP", f"{curr['clld']:+d}  ({ch_v})", "Liquidity Reversal Signal"),
    ]
    for x1, y1, x2, y2, lbl, val, sub in boxes:
        draw.rounded_rectangle([(x1, y1), (x2, y2)], radius=18, fill=crd_bg, outline=crd_brd, width=2)
        draw.text((x1 + 20, y1 + 14), lbl, font=f_lbl, fill=acc_c)
        draw.text((x1 + 20, y1 + 48), val, font=f_val, fill=(255, 255, 255))
        draw.text((x1 + 20, y1 + 96), sub, font=f_sub, fill=(210, 220, 215))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()

def send_telegram_photo(image_bytes: bytes, caption_html: str) -> None:
    tg_host = "api." + "telegram.org"
    url = f"https://{tg_host}/bot{BOT_TOKEN}/sendPhoto"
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
    cg_host = "www." + "coinglass.com"
    url = f"https://{cg_host}/liquidation-levels/{coin}"
    async with sem:
        page = await ctx.new_page()
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=25000)
            await page.wait_for_timeout(2500)
            btn = page.get_by_text("7D - 3m", exact=True)
            if await btn.count() > 0:
                await btn.first.click()
                await page.wait_for_timeout(2000)
            data = parse_cards(await page.inner_text("body"))
            if not data:
                await page.wait_for_timeout(2000)
                data = parse_cards(await page.inner_text("body"))
            return coin, data
        except Exception:
            return coin, None
        finally:
            await page.close()
            await asyncio.sleep(0.5)

async def main() -> None:
    state = json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.exists() else {}
    alerts, parsed = [], 0
    now_ist = datetime.now(IST).strftime("%m-%d %H:%M IST")
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        ctx = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            viewport={"width": 1440, "height": 900},
        )
        sem = asyncio.Semaphore(2)
        results = await asyncio.gather(*[check_coin(sem, ctx, c) for c in ASSETS])
        await browser.close()

    for coin, curr in results:
