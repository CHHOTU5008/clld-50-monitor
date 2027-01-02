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
MAX_DIST, MIN_STR, RISK_USD, LEV = 1.0, 150, 1.0, 20

def get_font(sz: int, b: bool = False):
    for p in [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if b else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if b else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]:
        if os.path.exists(p):
            return ImageFont.truetype(p, size=sz)
    return ImageFont.load_default()

def fprice(v: float) -> str:
    return f"{v:,.2f}" if v >= 1000 else (f"{v:,.4f}" if v >= 1 else f"{v:.6f}")

def pzone(z: str):
    p = re.split(r"\s*[–-]\s*", z.strip())
    a = float(p[0].replace(",", "").strip())
    b = float(p[1].replace(",", "").strip()) if len(p) > 1 else a
    return min(a, b), max(a, b)

def calc_plan(bull: bool, c: dict) -> dict:
    ent = float(c["price"].replace(",", "").strip())
    llo, _ = pzone(c["long_zone"])
    _, shi = pzone(c["short_zone"])
    if bull:
        sl = llo * 0.997 if (llo * 0.997) < ent else ent * 0.992
        rk = ent - sl
        slp = (rk / ent) * 100.0
        tp1 = ent + rk * 1.2
        tp2 = pzone(c["short_zone"])[0]
        if tp2 <= ent:
            tp2 = ent + rk * 2.0
        rr = (tp2 - ent) / rk if rk > 0 else 2.0
    else:
        sl = shi * 1.003 if (shi * 1.003) > ent else ent * 1.008
        rk = sl - ent
        slp = (rk / ent) * 100.0
        tp1 = ent - rk * 1.2
        tp2 = pzone(c["long_zone"])[1]
        if tp2 >= ent:
            tp2 = ent - rk * 2.0
        rr = (ent - tp2) / rk if rk > 0 else 2.0
    pos = RISK_USD / (slp / 100.0) if slp > 0 else 20.0
    return {
        "ent": fprice(ent), "sl": fprice(sl), "slp": round(slp, 2),
        "tp1": fprice(tp1), "tp2": fprice(tp2), "rr": round(rr, 1),
        "prof": round(RISK_USD * rr, 2), "mrg": round(pos / LEV, 2), "pos": round(pos, 1),
    }

def make_card(bull: bool, coin: str, c: dict, pl: dict, pch: int, now_ist: str) -> bytes:
    w, h = 860, 620
    lbl_n = DISPLAY_NAMES.get(coin, f"{coin}USDT")
    if bull:
        bg, brd, bbg, btx = (6, 44, 26), (0, 230, 118), (0, 200, 95), (5, 25, 14)
        cbg, cbrd, acc = (12, 68, 41), (24, 120, 74), (105, 255, 175)
        ttl, chv, t2l = "BULLISH TURN (LONG)", f"{pch} -> +{c['change_1h']}", "5. TARGET 2 (SHORT MAG)"
    else:
        bg, brd, bbg, btx = (52, 10, 18), (255, 59, 92), (245, 45, 78), (255, 255, 255)
        cbg, cbrd, acc = (82, 18, 30), (145, 34, 54), (255, 145, 162)
        ttl, chv, t2l = "BEARISH TURN (SHORT)", f"{pch:+d} -> {c['change_1h']}", "5. TARGET 2 (LONG MAG)"
    img = Image.new("RGB", (w, h), color=bg)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([(10, 10), (w - 10, h - 10)], radius=24, outline=brd, width=4)
    fc = get_font(36 if len(lbl_n) > 9 else 42, True)
    ft, fs, fl, fv = get_font(28, True), get_font(18, False), get_font(16, True), get_font(24, True)
    bb = d.textbbox((0, 0), f" {lbl_n} ", font=fc)
    d.rounded_rectangle([(32, 26), (64 + bb[2] - bb[0], 90)], radius=16, fill=bbg)
    d.text((48, 36), lbl_n, font=fc, fill=btx)
    d.text((w - 375, 28), ttl, font=ft, fill=brd)
    d.text((w - 375, 66), f"7D - 3m  |  {now_ist}", font=fs, fill=(225, 235, 230))
    boxes = [
        (32, 114, 418, 256, "1. SUGGESTED ENTRY", f"${pl['ent']}", "Single Market Entry"),
        (442, 114, 828, 256, "2. STOP-LOSS ($1 RISK)", f"${pl['sl']}", f"SL Distance: {pl['slp']}%"),
        (32, 276, 418, 418, "3. ENTRY MARGIN (20X)", f"${pl['mrg']} USDT", f"Pos: ${pl['pos']} | Max Loss: $1"),
        (442, 276, 828, 418, "4. TARGET 1 (SAFE 1.2R)", f"${pl['tp1']}", "Book 50% & SL to Cost (+$1.20)"),
        (32, 438, 418, 580, t2l, f"${pl['tp2']}", f"R:R = 1 : {pl['rr']}  (+${pl['prof']})"),
        (442, 438, 828, 580, "6. CLLD & 1H FLIP", f"{c['clld']:+d}  ({chv})", "Liquidity Reversal Signal"),
    ]
    for x1, y1, x2, y2, l, v, s in boxes:
        d.rounded_rectangle([(x1, y1), (x2, y2)], radius=18, fill=cbg, outline=cbrd, width=2)
        d.text((x1 + 20, y1 + 14), l, font=fl, fill=acc)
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
            if curr["long_dist"] <= MAX_DIST and curr["long_str"] >= MIN_STR and pch <= 0 and cch > 0 and la != "EARLY_BULLISH":
                sig = "EARLY_BULLISH"
                pl = calc_plan(True, curr)
                cap = f"🟢 <b>BULLISH TURN — <code>{lbl}</code></b> (20x | $1 SL)\n🎯 Entry: <code>${pl['ent']}</code> | 🛑 SL: <code>${pl['sl']}</code> ({pl['slp']}%)\n💵 Margin (20x): <code>${pl['mrg']}</code> (Pos: ${pl['pos']})\n🏆 TP1: <code>${pl['tp1']}</code> | TP2 (Short Mag): <code>${pl['tp2']}</code>\n📈 <b>Target 2 R:R:</b> <code>1 : {pl['rr']}</code> (<b>+${pl['prof']}</b>)"
                alerts.append((make_card(True, coin, curr, pl, pch, now_ist), cap))
            elif curr["short_dist"] <= MAX_DIST and curr["short_str"] >= MIN_STR and pch >= 0 and cch < 0 and la != "EARLY_BEARISH":
                sig = "EARLY_BEARISH"
