import asyncio, json, os, re, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from playwright.async_api import async_playwright

# Delta Exchange India के टॉप ~200 हाई-वॉल्यूम ट्रेडेबल कॉइन्स + Gold (XAU) & Silver (XAG)
COINS = list(dict.fromkeys([
    "XAU", "XAG",
    "BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "AVAX", "LINK", "DOT",
    "LTC", "BCH", "UNI", "ATOM", "NEAR", "APT", "ARB", "OP", "SUI", "SEI",
    "INJ", "TIA", "FIL", "ETC", "AAVE", "MKR", "RUNE", "SAND", "GALA", "TRX",
    "TON", "SHIB", "PEPE", "WIF", "BONK", "FET", "RENDER", "GRT", "ALGO", "VET",
    "ICP", "HBAR", "STX", "IMX", "LDO", "CRV", "DYDX", "GMX", "JUP", "PYTH",
    "TAO", "ONDO", "ENA", "WLD", "STRK", "ZRO", "EIGEN", "PENDLE", "JTO", "TRUMP",
    "MELANIA", "FARTCOIN", "POPCAT", "FLOKI", "MEME", "BOME", "NOT", "DOGS", "HMSTR", "CATI",
    "NEIRO", "PNUT", "ACT", "GOAT", "MOODENG", "VIRTUAL", "AI16Z", "GRIFFAIN", "AIXBT", "PENGU",
    "USUAL", "ME", "MOVE", "VANA", "BIO", "BERA", "IP", "KAITO", "RED", "GPS",
    "SHELL", "LAYER", "TST", "ANIME", "TRB", "ORDI", "SATS", "1000RATS", "KAS", "JASMY",
    "AR", "THETA", "EGLD", "FLOW", "XTZ", "EOS", "IOTA", "NEO", "KAVA", "MINA",
    "ROSE", "CHZ", "MANA", "AXS", "APE", "GMT", "ENJ", "ILV", "YGG", "BIGTIME",
    "PIXEL", "PORTAL", "ACE", "XAI", "MAGIC", "SUPER", "PRIME", "BEAMX", "RONIN", "MANTA",
    "ALT", "DYM", "SAGA", "OMNI", "BB", "IO", "ZK", "LISTA", "BANANA", "TON",
    "AERO", "BRETT", "DEGEN", "TOSHI", "MOG", "TURBO", "PEOPLE", "LUNC", "USTC", "COMP",
    "SNX", "SUSHI", "1INCH", "BAL", "YFI", "ZRX", "KNC", "UMA", "BAND", "API3",
    "ENS", "SSV", "ETHFI", "REZ", "SAFE", "EIGEN", "MORPHO", "OL", "ZETA", "OM",
    "POL", "MATIC", "FTM", "S", "CFX", "CKB", "ACH", "COTI", "CELR", "ANKR",
    "STORJ", "SC", "HOT", "ZIL", "ONT", "QTUM", "ICX", "ZEC", "DASH", "XMR",
    "RVN", "DGB", "BAT", "LRC", "SKL", "MASK", "CTSI", "OGN", "NKN", "DENT",
]))

DISPLAY_NAMES = {"XAU": "GOLD (XAU)", "XAG": "SILVER (XAG)"}
STATE_FILE = Path("state.json")
BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
IST = timezone(timedelta(hours=5, minutes=30))

# केवल पिछले 30 मिनट के अंदर बने ताज़ा सिग्नल ही भेजें
MAX_SIGNAL_AGE_MINUTES = 30

SIGNAL_PATTERN = re.compile(
    r"(Bullish\s*turn|Bearish\s*turn|Bullish\s*lean|Bearish\s*lean|Neutral[^\d\n]{0,15})\s*(\d{1,2}-\d{1,2}\s+\d{1,2}:\d{2})",
    re.IGNORECASE,
)

def send_telegram(text: str) -> None:
    tg_host = "api." + "telegram.org"
    url = f"https://{tg_host}/bot{BOT_TOKEN}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": CHAT_ID, "text": text, "parse_mode": "HTML"}).encode("utf-8")
    try:
        req = urllib.request.Request(url, data=data, method="POST")
        with urllib.request.urlopen(req, timeout=15) as resp:
            if resp.status != 200:
                print(f"Telegram HTTP status: {resp.status}")
    except Exception as exc:
        print(f"Telegram send error: {exc}")

def parse_ist_and_age_minutes(ts_str: str, now_ist: datetime):
    clean_ts = " ".join(ts_str.split())
    year = datetime.now(timezone.utc).year
    utc_dt = datetime.strptime(f"{year}-{clean_ts}", "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
    ist_dt = utc_dt.astimezone(IST)
    # साल बदलने (Dec 31 -> Jan 1) का एज-केस संभालें
    if (ist_dt - now_ist).total_seconds() > 86400 * 180:
        ist_dt = ist_dt.replace(year=ist_dt.year - 1)
    age_minutes = (now_ist - ist_dt).total_seconds() / 60.0
    return ist_dt.strftime("%m-%d %H:%M"), round(age_minutes, 1)

def extract_signal_and_time(page_text: str, now_ist: datetime):
    start = page_text.find("CLLD")
    block = page_text[start : start + 350] if start != -1 else page_text
    match = SIGNAL_PATTERN.search(block)
    if not match:
        return None
    label = " ".join(match.group(1).split())
    ts_ist, age_min = parse_ist_and_age_minutes(match.group(2), now_ist)
    return {"label": label, "timestamp": ts_ist, "age_min": age_min}

async def check_coin(sem: asyncio.Semaphore, ctx, coin: str, now_ist: datetime):
    cg_host = "www." + "coinglass.com"
    url = f"https://{cg_host}/liquidation-levels/{coin}"
    async with sem:
        page = await ctx.new_page()
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=20000)
            await page.wait_for_timeout(2000)
            body_text = await page.inner_text("body")
            return coin, extract_signal_and_time(body_text, now_ist)
        except Exception:
            return coin, None
        finally:
            await page.close()

async def main() -> None:
    state = json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.exists() else {}
    fresh_alerts = []
    parsed_count = 0
    now_ist = datetime.now(IST)
    now_str = now_ist.strftime("%m-%d %H:%M IST")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        ctx = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 800},
            timezone_id="UTC",
        )
        sem = asyncio.Semaphore(6)
        results = await asyncio.gather(*[check_coin(sem, ctx, c, now_ist) for c in COINS])
        await browser.close()

    for coin, curr in results:
        if not curr:
            continue
        parsed_count += 1
        prev = state.get(coin)
        name = DISPLAY_NAMES.get(coin, coin)

        # केवल तभी अलर्ट भेजें जब:
        # 1) सिग्नल का लेबल या टाइमस्टैम्प बदला हो
        # 2) और नया सिग्नल पिछले 30 मिनट के अंदर (0 <= age_min <= 30) बना हो
        is_new = (
            not isinstance(prev, dict)
            or prev.get("label") != curr["label"]
            or prev.get("timestamp") != curr["timestamp"]
        )
        is_fresh = 0 <= curr["age_min"] <= MAX_SIGNAL_AGE_MINUTES

        if is_new and is_fresh:
            icon = "🟢" if "bullish" in curr["label"].lower() else ("🔴" if "bearish" in curr["label"].lower() else "⚪")
            prev_lbl = prev.get("label", "None") if isinstance(prev, dict) else "None"
            fresh_alerts.append(
                f"{icon} <b>{name}</b>: {prev_lbl} ➔ <b>{curr['label']}</b>\n"
                f"   🕒 Signal Time: <code>{curr['timestamp']} IST</code> (<i>{int(curr['age_min'])}m ago</i>)"
            )

        state[coin] = curr

    state["_last_checked_ist"] = now_str
    state["_parsed_count"] = f"{parsed_count}/{len(COINS)}"
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")
    print(f"[{now_str}] Parsed {parsed_count}/{len(COINS)} Delta coins. Fresh alerts (<=30m): {len(fresh_alerts)}")

    if fresh_alerts:
        header = f"⚡ <b>FRESH CLLD SIGNALS (&lt;= 30m old)</b>\nChecked: <code>{now_str}</code>\n" + ("-" * 28) + "\n"
        msg = header + "\n".join(fresh_alerts)
        for i in range(0, len(msg), 3800):
            send_telegram(msg[i : i + 3800])

asyncio.run(main())
