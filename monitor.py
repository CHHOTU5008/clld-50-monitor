import asyncio
import json
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from playwright.async_api import async_playwright

COINS = [
    "XAU", "XAG",
    "BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "AVAX", "LINK", "DOT",
    "LTC", "BCH", "UNI", "ATOM", "NEAR", "APT", "ARB", "OP", "SUI", "SEI",
    "INJ", "TIA", "FIL", "ETC", "AAVE", "MKR", "RUNE", "SAND", "GALA", "TRX",
    "TON", "SHIB", "PEPE", "WIF", "BONK", "FET", "RENDER", "GRT", "ALGO", "VET",
    "ICP", "HBAR", "STX", "IMX", "LDO", "CRV", "DYDX", "GMX", "JUP", "PYTH",
]

DISPLAY_NAMES = {
    "XAU": "GOLD (XAU)",
    "XAG": "SILVER (XAG)",
}

STATE_FILE = Path("state.json")
BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
IST = timezone(timedelta(hours=5, minutes=30))

SIGNAL_PATTERN = re.compile(
    r"(Bullish\s*turn|Bearish\s*turn|Bullish\s*lean|Bearish\s*lean|Neutral[^\d\n]{0,15})\s*(\d{1,2}-\d{1,2}\s+\d{1,2}:\d{2})",
    re.IGNORECASE,
)


def send_telegram(text: str) -> None:
    tg_base = "https://" + "api.telegram.org"
    url = f"{tg_base}/bot{BOT_TOKEN}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": CHAT_ID, "text": text}).encode("utf-8")
    try:
        req = urllib.request.Request(url, data=data, method="POST")
        with urllib.request.urlopen(req, timeout=15) as resp:
            if resp.status != 200:
                print(f"Telegram HTTP status: {resp.status}")
    except Exception as exc:
        print(f"Telegram send error: {exc}")


def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception as exc:
            print(f"State load warning: {exc}")
            return {}
    return {}


def save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def utc_to_ist(ts_str: str) -> str:
    clean_ts = " ".join(ts_str.split())
    year = datetime.now(timezone.utc).year
    dt = datetime.strptime(f"{year}-{clean_ts}", "%Y-%m-%d %H:%M")
    ist_dt = dt + timedelta(hours=5, minutes=30)
    return ist_dt.strftime("%m-%d %H:%M")


def extract_signal_and_time(page_text: str):
    start = page_text.find("CLLD")
    block = page_text[start : start + 350] if start != -1 else page_text
    match = SIGNAL_PATTERN.search(block)
    if not match:
        return None
    label = " ".join(match.group(1).split())
    timestamp = utc_to_ist(match.group(2))
    return {"label": label, "timestamp": timestamp}


async def check_coin(semaphore: asyncio.Semaphore, context, coin: str):
    cg_base = "https://" + "https://coinglass.com"
    url = f"{cg_base}/liquidation-levels/{coin}"
    async with semaphore:
        page = await context.new_page()
        await page.route(
            "**/*",
            lambda route: route.abort()
            if route.request.resource_type in ["image", "media", "font", "stylesheet"]
            else route.continue_(),
        )
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=20000)
            await page.wait_for_timeout(2000)
            body_text = await page.inner_text("body")
            return coin, extract_signal_and_time(body_text)
        except Exception as exc:
            print(f"{coin} error: {exc}")
            return coin, None
        finally:
            await page.close()


async def main() -> None:
    state = load_state()
    changed_alerts = []
    now_ist = datetime.now(IST).strftime("%m-%d %H:%M IST")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 800},
            timezone_id="UTC",
        )
        semaphore = asyncio.Semaphore(5)
        tasks = [check_coin(semaphore, context, coin) for coin in COINS]
        results = await asyncio.gather(*tasks)
        await browser.close()

    for coin, current in results:
        if not current:
            continue
        prev = state.get(coin)
        name = DISPLAY_NAMES.get(coin, coin)
        if prev is None:
            state[coin] = current
        elif prev.get("label", "").lower() != current["label"].lower():
            state[coin] = current
            changed_alerts.append(
                f"{name}: {prev['label']} ({prev['timestamp']} IST) -> {current['label']} ({current['timestamp']} IST)"
            )
        else:
            state[coin] = current

    save_state(state)

    if changed_alerts:
        msg = f"CLLD Signal Update (Checked: {now_ist}):\n" + "\n".join(changed_alerts)
        for i in range(0, len(msg), 3800):
            send_telegram(msg[i : i + 3800])
    else:
        print(f"[{now_ist}] No new label changes across {len(COINS)} assets.")


if __name__ == "__main__":
    asyncio.run(main())
