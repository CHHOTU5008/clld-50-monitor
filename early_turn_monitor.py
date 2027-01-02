import asyncio, io, json, os, re, urllib.request, uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from playwright.async_api import async_playwright

ASSETS = list(dict.fromkeys([
    "BTC", "SOL", "XRP", "XAU", "XAG", "ETH", "BNB", "DOGE", "ADA", "AVAX",
    "LINK", "DOT", "LTC", "BCH", "UNI", "ATOM", "NEAR", "APT", "ARB", "OP",
    "SUI", "SEI", "INJ", "TIA", "FIL", "ETC", "AAVE", "MKR", "RUNE", "SAND",
    "GALA", "TRX", "TON", "SHIB", "PEPE", "WIF", "BONK", "FET", "RENDER", "GRT",
    "ALGO", "VET", "ICP", "HBAR", "STX", "IMX", "LDO", "CRV", "DYDX", "GMX", "JUP", "PYTH",
]))
NAMES = {"XAU": "GOLD (XAU)", "XAG": "SILVER (XAG)"}
STATE_FILE = Path("early_state.json")
BOT_TOKEN, CHAT_ID = os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"]
IST = timezone(timedelta(hours=5, minutes=30))

def fnt(sz, b=False):
    for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if b else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]:
        if os.path.exists(p): return ImageFont.truetype(p, size=sz)
    return ImageFont.load_default()

def fp(v):
    return f"{v:,.2f}" if v >= 1000 else (f"{v:,.4f}" if v >= 1 else f"{v:.6f}")

def pz(z):
    p = [float(x.replace(",", "").strip()) for x in re.split(r"\s*[–-]\s*", z.strip())]
    return min(p), max(p)

def plan(bull, c):
    ent = float(c["price"].replace(",", "").strip())
    llo, lhi = pz(c["long_zone"])
    slo, shi = pz(c["short_zone"])
    sl = (llo * 0.997 if llo * 0.997 < ent else ent * 0.992) if bull else (shi * 1.003 if shi * 1.003 > ent else ent * 1.008)
    rk = abs(ent - sl)
    slp = (rk / ent) * 100.0
    tp1 = ent + rk * 1.2 if bull else ent - rk * 1.2
    tp2 = (slo if slo > ent else ent + rk * 2.0) if bull else (lhi if lhi < ent else ent - rk * 2.0)
    rr = abs(tp2 - ent) / rk if rk > 0 else 2.0
    pos = 1.0 / (slp / 100.0) if slp > 0 else 20.0
    return {"ent": fp(ent), "sl": fp(sl), "slp": round(slp, 2), "tp1": fp(tp1), "tp2": fp(tp2), "rr": round(rr, 1), "prof": round(rr, 2), "mrg": round(pos / 20.0, 2), "pos": round(pos, 1)}

def card(bull, coin, c, pl, pch, now):
    w, h, lbl = 860, 620, NAMES.get(coin, f"{coin}USDT")
    bg, brd, bbg, btx = ((6, 44, 26), (0, 230, 118), (0, 200, 95), (5, 25, 14)) if bull else ((52, 10, 18), (255, 59, 92), (245, 45, 78), (255, 255, 255))
    cbg, cbrd, acc = ((12, 68, 41), (24, 120, 74), (105, 255, 175)) if bull else ((82, 18, 30), (145, 34, 54), (255, 145, 162))
    ttl = "BULLISH TURN (LONG)" if bull else "BEARISH TURN (SHORT)"
    chv = f"{pch} -> +{c['change_1h']}" if bull else f"{pch:+d} -> {c['change_1h']}"
    t2l = "5. TARGET 2 (SHORT MAG)" if bull else "5. TARGET 2 (LONG MAG)"
    img = Image.new("RGB", (w, h), color=bg)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([(10, 10), (w - 10, h - 10)], radius=24, outline=brd, width=4)
    fc, ft, fs, fl, fv = fnt(36 if len(lbl) > 9 else 42, True), fnt(28, True), fnt(18), fnt(16, True), fnt(24, True)
    bb = d.textbbox((0, 0), f" {lbl} ", font=fc)
    d.rounded_rectangle([(32, 26), (64 + bb[2] - bb[0], 90)], radius=16, fill=bbg)
    d.text((48, 36), lbl, font=fc, fill=btx)
    d.text((w - 375, 28), ttl, font=ft, fill=brd)
    d.text((w - 375, 66), f"7D - 3m  |  {now}", font=fs, fill=(225, 235, 230))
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

def send_photo(img_b, cap):
    url = "https://" + "api." + "telegram.org" + f"/bot{BOT_TOKEN}/sendPhoto"
    bnd = f"----B{uuid.uuid4().hex}"
    body = b"".join([
        f'--{bnd}\r\nContent-Disposition: form-data; name="chat_id"\r\n\r\n{CHAT_ID}\r\n'.encode(),
        f'--{bnd}\r\nContent-Disposition: form-data; name="parse_mode"\r\n\r\nHTML\r\n'.encode(),
        f'--{bnd}\r\nContent-Disposition: form-data; name="caption"\r\n\r\n{cap}\r\n'.encode(),
        f'--{bnd}\r\nContent-Disposition: form-data; name="photo"; filename="a.png"\r\nContent-Type: image/png\r\n\r\n'.encode() + img_b + f"\r\n--{bnd}--\r\n".encode(),
    ])
    try:
        urllib.request.urlopen(urllib.request.Request(url, data=body, headers={"Content-Type": f"multipart/form-data; boundary={bnd}"}, method="POST"), timeout=20)
    except Exception as e:
        print(f"TG_ERR: {e}")

def cnum(s):
    return float(s.replace("−", "-").replace("–", "-").replace(",", "").replace("%", "").strip())

def parse_cards(txt):
    try:
        pm = re.search(r"Last price\s*([\d,\.]+)", txt, re.I)
        sm = re.search(r"Nearest short magnet zone\s*([\d,\.]+\s*[–-]\s*[\d,\.]+)\s*([+\-−]?[\d\.]+%)\s*·\s*Strength\s*(\d+)", txt, re.I)
        lm = re.search(r"Nearest long magnet zone\s*([\d,\.]+\s*[–-]\s*[\d,\.]+)\s*([+\-−]?[\d\.]+%)\s*·\s*Strength\s*(\d+)", txt, re.I)
        cm = re.search(r"Cumulative Liquidation Levels Delta\s*([+\-−]?[\d,]+).*?1h change\s*([+\-−]?[\d,]+)", txt, re.I | re.S)
        if not (pm and sm and lm and cm): return None
        return {"price": pm.group(1).strip(), "short_zone": sm.group(1).strip(), "short_dist": abs(cnum(sm.group(2))), "short_str": int(sm.group(3)), "long_zone": lm.group(1).strip(), "long_dist": abs(cnum(lm.group(2))), "long_str": int(lm.group(3)), "clld": int(cnum(cm.group(1))), "change_1h": int(cnum(cm.group(2)))}
    except Exception:
        return None

async def check_coin(sem, ctx, coin):
    url = "https://" + "www." + "coinglass.com" + f"/liquidation-levels/{coin}"
    async with sem:
        p = await ctx.new_page()
        try:
            await p.goto(url, wait_until="domcontentloaded", timeout=25000)
            await p.wait_for_timeout(2500)
            btn = p.get_by_text("7D - 3m", exact=True)
            if await btn.count() > 0:
                await btn.first.click()
                await p.wait_for_timeout(2000)
            d = parse_cards(await p.inner_text("body"))
            if not d:
                await p.wait_for_timeout(2000)
                d = parse_cards(await p.inner_text("body"))
            return coin, d
        except Exception:
            return coin, None
        finally:
            await p.close()
            await asyncio.sleep(0.5)

async def main():
    state = json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.exists() else {}
    alerts, parsed, now = [], 0, datetime.now(IST).strftime("%m-%d %H:%M IST")
    async with async_playwright() as p:
        br = await p.chromium.launch(headless=True)
        ctx = await br.new_context(user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36", viewport={"width": 1440, "height": 900})
        sem = asyncio.Semaphore(2)
        res = await asyncio.gather(*[check_coin(sem, ctx, c) for c in ASSETS])
        await br.close()
    for coin, curr in res:
        if not curr: continue
        parsed += 1
        prev, sig, lbl = state.get(coin), None, NAMES.get(coin, f"{coin}USDT")
        if isinstance(prev, dict):
            pch, cch, la = prev.get("change_1h", 0), curr["change_1h"], prev.get("last_alert_type")
            if curr["long_dist"] <= 1.0 and curr["long_str"] >= 150 and pch <= 0 and cch > 0 and la != "EARLY_BULLISH":
                sig, pl = "EARLY_BULLISH", plan(True, curr)
                cap = f"🟢 <b>BULLISH TURN — <code>{lbl}</code></b> (20x | $1 SL)\n🎯 Entry: <code>${pl['ent']}</code> | 🛑 SL: <code>${pl['sl']}</code> ({pl['slp']}%)\n💵 Margin (20x): <code>${pl['mrg']}</code> | 🏆 TP1: <code>${pl['tp1']}</code> | TP2: <code>${pl['tp2']}</code>\n📈 <b>Target 2 R:R:</b> <code>1 : {pl['rr']}</code> (<b>+${pl['prof']}</b>)"
                alerts.append((card(True, coin, curr, pl, pch, now), cap))
            elif curr["short_dist"] <= 1.0 and curr["short_str"] >= 150 and pch >= 0 and cch < 0 and la != "EARLY_BEARISH":
                sig, pl = "EARLY_BEARISH", plan(False, curr)
                cap = f"🔴 <b>BEARISH TURN — <code>{lbl}</code></b> (20x | $1 SL)\n🎯 Entry: <code>${pl['ent']}</code> | 🛑 SL: <code>${pl['sl']}</code> ({pl['slp']}%)\n💵 Margin (20x): <code>${pl['mrg']}</code> | 🏆 TP1: <code>${pl['tp1']}</code> | TP2: <code>${pl['tp2']}</code>\n📉 <b>Target 2 R:R:</b> <code>1 : {pl['rr']}</code> (<b>+${pl['prof']}</b>)"
                alerts.append((card(False, coin, curr, pl, pch, now), cap))
        curr["last_alert_type"] = sig if sig else (prev.get("last_alert_type") if isinstance(prev, dict) else None)
        state[coin] = curr
    state["_last_checked_ist"], state["_parsed_count"] = now, f"{parsed}/{len(ASSETS)}"
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")
    print(f"[{now}] Parsed {parsed}/{len(ASSETS)} assets.")
    for img, cap in alerts:
        send_photo(img, cap)
        await asyncio.sleep(0.5)
    if not alerts and isinstance(state.get("BTC"), dict):
        pl = plan(True, state["BTC"])
        send_photo(card(True, "BTC", state["BTC"], pl, -15, now), f"🧪 <b>TEST CARD (R:R 1:{pl['rr']} | 20x Margin: ${pl['mrg']})</b> — नया लेआउट चेक करें! ({now})")

asyncio.run(main())
