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
MAX_MAGNET_DIST_PCT, MIN_MAGNET_STRENGTH = 1.0, 150
FIXED_RISK_USD, LEVERAGE = 1.0, 20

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
    return f"{val:,.4f}" if val >= 1 else f"{val:.6f}"

def parse_zone(z: str):
    p = re.split(r"\s*[–-]\s*", z.strip())
    lo = float(p[0].replace(",", "").strip())
    hi = float(p[1].replace(",", "").strip()) if len(p) > 1 else lo
    return min(lo, hi), max(lo, hi)

def calc_plan(is_bull: bool, curr: dict) -> dict:
    entry = float(curr["price"].replace(",", "").strip())
    l_lo, l_hi = parse_zone(curr["long_zone"])
    s_lo, s_hi = parse_zone(curr["short_zone"])
    if is_bull:
        sl = l_lo * 0.997 if (l_lo * 0.997) < entry else entry * 0.992
        risk = entry - sl
        sl_pct = (risk / entry) * 100.0
        tp1 = entry + (risk * 1.2)
        tp2 = s_lo if s_lo > entry else entry + (risk * 2.0)
        rr = (tp2 - entry) / risk if risk > 0 else 2.0
    else:
        sl = s_hi * 1.003 if (s_hi * 1.003) > entry else entry * 1.008
        risk = sl - entry
        sl_pct = (risk / entry) * 100.0
        tp1 = entry - (risk * 1.2)
        tp2 = l_hi if l_hi < entry else entry - (risk * 2.0)
        rr = (entry - tp2) / risk if risk > 0 else 2.0
    pos_usd = FIXED_RISK_USD / (sl_pct / 100.0) if sl_pct > 0 else 20.0
    return {
        "entry": fmt_price(entry), "sl": fmt_price(sl), "sl_pct": round(sl_pct, 2),
        "tp1": fmt_price(tp1), "tp2": fmt_price(tp2), "rr": round(rr, 1),
        "profit": round(FIXED_RISK_USD * rr, 2), "margin": round(pos_usd / LEVERAGE, 2),
        "pos": round(pos_usd, 1),
    }

def make_card(is_bull: bool, coin: str, curr: dict, plan: dict, p_ch: int, now_ist: str) -> bytes:
    w, h = 860, 620
    lbl_name = DISPLAY_NAMES.get(coin, f"{coin}USDT")
    if is_bull:
        bg_c, brd_c, bdg_bg, bdg_txt = (6, 44, 26), (0, 230, 118), (0, 200, 95), (5, 25, 14)
        crd_bg, crd_brd, acc_c = (12, 68, 41), (24, 120, 74), (105, 255, 175)
        title, ch_v, tp2_l = "BULLISH TURN (LONG)", f"{p_ch} -> +{curr['change_1h']}", "5. TARGET 2 (SHORT MAG)"
    else:
        bg_c, brd_c, bdg_bg, bdg_txt = (52, 10, 18), (255, 59, 92), (245, 45, 78), (255, 255, 255)
        crd_bg, crd_brd, acc_c = (82, 18, 30), (145, 34, 54), (255, 145, 162)
        title, ch_v, tp2_l = "BEARISH TURN (SHORT)", f"{p_ch:+d} -> {curr['change_1h']}", "5. TARGET 2 (LONG MAG)"
    img = Image.new("RGB", (w, h), color=bg_c)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([(10, 10), (w - 10, h - 10)], radius=24, outline=brd_c, width=4)
    fc = get_font(36 if len(lbl_name) > 9 else 42, True)
    ft, fs, fl, fv = get_font(28, True), get_font(18, False), get_font(16, True), get_font(24, True)
    bb = d.textbbox((0, 0), f" {lbl_name} ", font=fc)
    d.rounded_rectangle([(32, 26), (64 + bb[2] - bb[0], 90)], radius=16, fill=bdg_bg)
    d.text((48, 36), lbl_name, font=fc, fill=bdg_txt)
    d.text((w - 375, 28), title, font=ft, fill=brd_c)
    d.text((w - 375, 66), f"7D - 3m  |  {now_ist}", font=fs, fill=(225, 235, 230))
    boxes = [
        (32, 114, 418, 256, "1. SUGGESTED ENTRY", f"${plan['entry']}", "Single Market Entry"),
        (442, 114, 828, 256, "2. STOP-LOSS ($1 RISK)", f"${plan['sl']}", f"SL Distance: {plan['sl_pct']}%"),
        (32, 276, 418, 418, "3. ENTRY MARGIN (20X)", f"${plan['margin']} USDT", f"Pos: ${plan['pos']} | Max Loss: $1"),
        (442, 276, 828, 418, "4. TARGET 1 (SAFE 1.2R)", f"${plan['tp1']}", "Book 50% & SL to Cost (+$1.20)"),
        (32, 438, 418, 580, tp2_l, f"${plan['tp2']}", f"R:R = 1 : {plan['rr']}  (+${plan['profit']})"),
        (442, 438, 828, 580, "6. CLLD & 1H FLIP", f"{curr['clld']:+d}  ({ch_v})", "Liquidity Reversal Signal"),
    ]
    for x1, y1, x2, y2, l, v, s in boxes:
        d.rounded_rectangle([(x1, y1), (x2, y2)], radius=18, fill=crd_bg, outline=crd_brd, width=2)
        d.text((x1 + 20, y1 + 14), l, font=fl, fill=acc_c)
        d.text((x1 + 20, y1 + 48), v, font=fv, fill=(255, 255, 255))
        d.text((x1 + 20, y1 + 96), s, font=fs, fill=(210, 220, 215))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()

def send_photo(img_b: bytes, cap_html: str) -> None:
    url = "https://" + "api.telegram.org" + f"/bot{BOT_TOKEN}/sendPhoto"
    bnd = f"----Boundary{uuid.uuid4().hex}"
    parts = [
        f'--{bnd}\r\nContent-Disposition: form-data; name="chat_id"\r\n\r\n{CHAT_ID}\r\n'.encode(),
        f'--{bnd}\r\nContent-Disposition: form-data; name="parse_mode"\r\n\r\nHTML\r\n'.encode(),
        f'--{bnd}\r\nContent-Disposition: form-data; name="caption"\r\n\r\n{cap_html}\r\n'.encode(),
        f'--{bnd}\r\nContent-Disposition: form-data; name="photo"; filename="alert.png"\r\nContent-Type: image/png\r\n\r\n'.encode() + img_b + f"\r\n--{bnd}--\r\n".encode(),
    ]
    req = urllib.request.Request(url, data=b"".join(parts), headers={"Content-Type": f"multipart/form-data; boundary={bnd}"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            print(f"TELEGRAM_OK: {r.status}")
    except Exception as e:
        print(f"TELEGRAM_ERR: {e}")

def cnum(s: str) -> float:
    return float(s.replace("−", "-").replace("–", "-").replace(",", "").replace("%", "").strip())

def parse_cards(txt: str):
    try:
        pm = re.search(r"Last price\s*([\d,\.]+)", txt, re.I)
        sm = re.search(r"Nearest short magnet zone\s*([\d,\.]+\s*[–-]\s*[\d,\.]+)\s*([+\-−]?[\d\.]+%)\s*·\s*Strength\s*(\d+)", txt, re.I)
        lm = re.search(r"Nearest long magnet zone\s*([\d,\.]+\s*[–-]\s*[\d,\.]+)\s*([+\-−]?[\d\.]+%)\s*·\s*Strength\s*(\d+)", txt, re.I)
        cm = re.search(r"Cumulative Liquidation Levels Delta\s*([+\-−]?[\d,]+).*?1h change\s*([+\-−]?[\d,]+)", txt, re.I | re.S)
        if not (pm and sm and lm and cm):
            return None
        return {
            "price": pm.group(1).strip(), "short_zone": sm.group(1).strip(),
            "short_dist": abs(cnum(sm.group(2))), "short_str": int(sm.group(3)),
            "long_zone": lm.group(1).strip(), "long_dist": abs(cnum(lm.group(2))),
            "long_str": int(lm.group(3)), "clld": int(cnum(cm.group(1))),
            "change_1h": int(cnum(cm.group(2))),
        }
    except Exception:
        return None

async def check_coin(sem: asyncio.Semaphore, ctx, coin: str):
    url = "https://" + "https://coinglass.com" + f"/liquidation-levels/{coin}"
    async with sem:
        page = await ctx.new_page()
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=25000)
            await page.wait_for_timeout(2500)
            btn = page.get_by_text("7D - 3m", exact=True)
            if await btn.count() > 0:
                await btn.first.click()
                await page.wait_for_timeout(2000)
            d = parse_cards(await page.inner_text("body"))
            if not d:
                await page.wait_for_timeout(2000)
                d = parse_cards(await page.inner_text("body"))
            return coin, d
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
        br = await p.chromium.launch(headless=True)
        ctx = await br.new_context(user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36", viewport={"width": 1440, "height": 900})
        sem = asyncio.Semaphore(2)
        res = await asyncio.gather(*[check_coin(sem, ctx, c) for c in ASSETS])
        await br.close()
    for coin, curr in res:
        if not curr:
            continue
        parsed += 1
        prev = state.get(coin)
        sig, lbl = None, DISPLAY_NAMES.get(coin, f"{coin}USDT")
        if isinstance(prev, dict):
            pch, cch, la = prev.get("change_1h", 0), curr["change_1h"], prev.get("last_alert_type")
            if curr["long_dist"] <= MAX_MAGNET_DIST_PCT and curr["long_str"] >= MIN_MAGNET_STRENGTH and pch <= 0 and cch > 0 and la != "EARLY_BULLISH":
                sig = "EARLY_BULLISH"
                pl = calc_plan(True, curr)
