import json
import os
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from playwright.sync_api import sync_playwright

COINS = [
    "BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "AVAX", "LINK", "DOT",
    "LTC", "BCH", "UNI", "ATOM", "NEAR", "APT", "ARB", "OP", "SUI", "SEI",
    "INJ", "TIA", "FIL", "ETC", "AAVE", "MKR", "RUNE", "SAND", "GALA", "TRX",
    "TON", "SHIB", "PEPE", "WIF", "BONK", "FET", "RENDER", "GRT", "ALGO", "VET",
    "ICP", "HBAR", "STX", "IMX", "LDO", "CRV", "DYDX", "GMX", "JUP", "PYTH",
]

STATE_FILE = Path("state.json")
BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

SIGNAL_PATTERN = re.compile(
    r"(Bullish\s*turn|Bearish\s*turn|Bullish\s*lean|Bearish\s*lean|Neutral[^\d\n]{0,15})\s*(\d{1,2}-\d{1,2}\s+\d{1,2}:\d{2})",
    re.IGNORECASE,
)

def send_telegram(text: str) -> None:
    base = "https://" + "api." + "telegram.org"
    url = f"{base}/bot{BOT_TOKEN}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": CHAT_ID, "text": text}).encode()
    urllib.request.urlopen(url, data=data, timeout=15)

def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {}

def save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")

def utc_to_ist(ts_str: str) -> str:
    clean_ts = " ".join(ts_str.split())
    year = datetime.utcnow().year
    dt = datetime.strptime(f"{year}-{clean_ts}", "%Y-%m-%d %H:%M")
    ist_dt = dt + timedelta(hours=5, minutes=30)
    return ist_dt.strftime("%m-%d %H:%M")

def extract_signal_and_time(page_text: str):
    start = page_text.find("CLLD")
    block = page_text[start : start + 300] if start != -1 else page_text
    match = SIGNAL_PATTERN.search(block)
    if not match:
        return None
    label = " ".join(match.group(1).split())
    timestamp = utc_to_ist(match.group(2))
    return {"label": label, "timestamp": timestamp}

def main() -> None:
    state = load_state()
    changed_alerts = []
    site = "https://" + "www." + "coinglass.com"

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36",
            viewport={"width": 1440, "height": 900},
        )
        page = context.new_page()

        for coin in COINS:
            url = f"{site}/liquidation-levels/{coin}"
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=25000)
                page.wait_for_timeout(3000)
                current = extract_signal_and_time(page.inner_text("body"))
                if not current:
                    continue

                prev = state.get(coin)
                if prev != current:
                    state[coin] = current
                    if prev is not None:
                        changed_alerts.append(
                            f"{coin}: {prev['label']} ({prev['timestamp']} IST) -> {current['label']} ({current['timestamp']} IST)"
                        )
            except Exception as exc:
                print(f"{coin} error: {exc}")

            time.sleep(1.0)

        browser.close()

    save_state(state)

    if changed_alerts:
        msg = "CLLD Signal Update (IST):\n" + "\n".join(changed_alerts)
        for i in range(0, len(msg), 3800):
            send_telegram(msg[i : i + 3800])

if __name__ == "__main__":
    main()
