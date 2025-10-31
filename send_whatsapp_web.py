import argparse
import pathlib
import random
import re
import time
import urllib.parse
from typing import List

from selenium import webdriver
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

try:
    from selenium.webdriver.edge.options import Options as EdgeOptions
    HAS_EDGE = True
except Exception:
    HAS_EDGE = False

WA_WEB_BASE = "https://web.whatsapp.com"
WA_SEND_URL = "https://web.whatsapp.com/send?phone={phone}&text={text}"

def load_message(path: pathlib.Path) -> str:
    msg = path.read_text(encoding="utf-8").rstrip("\n")
    if not msg.strip():
        raise SystemExit("message.txt is empty.")
    return msg

def normalize_number(raw: str, default_cc: str) -> str:
    raw = raw.strip()
    if not raw or raw.startswith("#"):
        return ""
    if raw.startswith("+"):
        digits = "+" + re.sub(r"\D", "", raw[1:])
    else:
        digits = re.sub(r"\D", "", raw)
    if not digits:
        return ""
    if digits.startswith("+"):
        pure = re.sub(r"\D", "", digits)
        if 8 <= len(pure) <= 15:
            return "+" + pure
        return ""
    else:
        d = digits.lstrip("0")
        if len(d) == 10:
            return default_cc + d
        elif 8 <= len(d) <= 15:
            return "+" + d
        return ""

def load_numbers(path: pathlib.Path, default_cc: str, skip_invalid: bool) -> List[str]:
    raw = path.read_text(encoding="utf-8").splitlines()
    nums, bad = [], []
    for line in raw:
        n = normalize_number(line, default_cc)
        if n:
            nums.append(n)
        else:
            if line.strip() and not line.strip().startswith("#"):
                bad.append(line.strip())
    if bad and not skip_invalid:
        raise SystemExit(f"Found invalid numbers (fix or use --skip-invalid): {bad}")
    seen, unique = set(), []
    for n in nums:
        if n not in seen:
            seen.add(n)
            unique.append(n)
    return unique

def create_driver(browser: str, profile_dir: pathlib.Path):
    profile_dir.mkdir(parents=True, exist_ok=True)
    if browser == "edge":
        if not HAS_EDGE:
            raise SystemExit("Edge support not available.")
        options = EdgeOptions()
        options.add_argument(f"--user-data-dir={str(profile_dir.resolve())}")
    else:
        options = ChromeOptions()
        options.add_argument(f"--user-data-dir={str(profile_dir.resolve())}")
    options.add_argument("--disable-notifications")
    options.add_argument("--start-maximized")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--remote-allow-origins=*")
    options.page_load_strategy = "eager"
    try:
        driver = webdriver.Edge(options=options) if browser == "edge" else webdriver.Chrome(options=options)
    except WebDriverException:
        time.sleep(2)
        driver = webdriver.Edge(options=options) if browser == "edge" else webdriver.Chrome(options=options)
    driver.set_page_load_timeout(120)
    driver.implicitly_wait(0.5)
    return driver

def _exists(driver, by, sel):
    try:
        return len(driver.find_elements(by, sel)) > 0
    except Exception:
        return False

def wait_for_login(driver, total_timeout: int = 300, per_try_timeout: int = 4, refresh_every: int = 45, verbose: bool = True):
    driver.get(WA_WEB_BASE)
    start = time.time()
    last_refresh = time.time()
    told_qr = False
    logged_in_selectors = [
        (By.CSS_SELECTOR, "[data-testid='chat-list-search']"),
        (By.CSS_SELECTOR, "div[aria-label='Chat list']"),
        (By.CSS_SELECTOR, "header[role='banner']"),
        (By.CSS_SELECTOR, "div[data-testid='app-bar']"),
        (By.CSS_SELECTOR, "div[contenteditable='true'][data-tab='10']"),
    ]
    qr_selectors = [
        (By.CSS_SELECTOR, "canvas[aria-label='Scan me!']"),
        (By.XPATH, "//div[contains(.,'Use WhatsApp on your computer') or contains(.,'Link with phone number')]"),
        (By.CSS_SELECTOR, "div[data-testid='qrcode']"),
    ]
    while True:
        elapsed = time.time() - start
        if elapsed > total_timeout:
            raise TimeoutException("Timed out waiting for WhatsApp Web login.")
        try:
            btns = driver.find_elements(By.XPATH, "//div[@role='button' and .//span[contains(.,'Use Here')]]")
            if btns:
                btns[0].click()
                if verbose:
                    print("[info] Clicked 'Use Here'")
                time.sleep(1.5)
        except Exception:
            pass
        try:
            cands = driver.find_elements(By.XPATH, "//button[.//div[contains(.,'Continue')] or contains(.,'Got it') or contains(.,'Allow')]")
            if cands:
                cands[0].click()
                if verbose:
                    print("[info] Dismissed a banner")
                time.sleep(1.0)
        except Exception:
            pass
        for by, sel in logged_in_selectors:
            if _exists(driver, by, sel):
                if verbose:
                    print("[ok] Logged in to WhatsApp Web.")
                return
        qr_seen = any(_exists(driver, by, sel) for by, sel in qr_selectors)
        if qr_seen and not told_qr:
            if verbose:
                print("[wait] QR screen detected — please scan with your phone.")
            told_qr = True
        if time.time() - last_refresh > refresh_every:
            if verbose:
                print("[info] Refreshing page...")
            try:
                driver.refresh()
            except Exception:
                pass
            last_refresh = time.time()
        time.sleep(per_try_timeout)

def safe_get(driver, url, tries=2):
    for i in range(tries):
        try:
            driver.get(url)
            return
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(1.5)

def _wait_send_button(wait: WebDriverWait):
    candidates = [
        (By.CSS_SELECTOR, "div[role='button'][data-testid='compose-btn-send']"),
        (By.CSS_SELECTOR, "button[aria-label='Send']"),
        (By.XPATH, "//button[.//span[@data-icon='send']]"),
        (By.XPATH, "//span[@data-icon='send']/ancestor::button"),
    ]
    last = None
    for by, sel in candidates:
        try:
            return wait.until(EC.element_to_be_clickable((by, sel)))
        except Exception as e:
            last = e
    raise last

def _focus_composer_and_send(wait: WebDriverWait) -> bool:
    composer_selectors = [
        (By.CSS_SELECTOR, "div[contenteditable='true'][data-tab='10']"),
        (By.CSS_SELECTOR, "div[contenteditable='true'][role='textbox']"),
        (By.XPATH, "//div[@contenteditable='true' and @data-tab='10']"),
    ]
    for by, sel in composer_selectors:
        try:
            el = wait.until(EC.presence_of_element_located((by, sel)))
            try:
                el.click()
            except Exception:
                pass
            el.send_keys(Keys.ENTER)
            time.sleep(1.0)
            return True
        except Exception:
            continue
    return False

def send_one(driver, number: str, message: str, per_send_timeout: int = 30) -> bool:
    url = WA_SEND_URL.format(
        phone=re.sub(r"\D", "", number),
        text=urllib.parse.quote_plus(message)
    )
    attempts = 3
    for attempt in range(1, attempts + 1):
        try:
            safe_get(driver, url)
            wait = WebDriverWait(driver, per_send_timeout)
            try:
                send_btn = _wait_send_button(wait)
                send_btn.click()
                time.sleep(1.0)
                return True
            except Exception:
                if _focus_composer_and_send(wait):
                    return True
                try:
                    driver.refresh()
                    wait = WebDriverWait(driver, per_send_timeout)
                    send_btn = _wait_send_button(wait)
                    send_btn.click()
                    time.sleep(1.0)
                    return True
                except Exception:
                    pass
        except Exception:
            try:
                driver.get("about:blank")
            except Exception:
                pass
            time.sleep(1.5)
        time.sleep(1.5 + 1.0 * attempt)
    return False

def main():
    ap = argparse.ArgumentParser(description="WhatsApp Web bulk sender")
    ap.add_argument("--numbers", required=True, help="Path to numbers.txt")
    ap.add_argument("--message-file", required=True, help="Path to message.txt")
    ap.add_argument("--country", default="+91", help="Default country code")
    ap.add_argument("--sleep", type=float, default=2.0, help="Sleep between sends")
    ap.add_argument("--jitter", type=float, default=1.0, help="Random jitter")
    ap.add_argument("--skip-invalid", action="store_true", help="Skip invalid numbers")
    ap.add_argument("--profile", default="./.chrome-wa", help="Browser profile dir")
    ap.add_argument("--browser", choices=["chrome", "edge"], default="chrome", help="Browser to use")
    ap.add_argument("--login-timeout", type=int, default=300, help="Login timeout")
    ap.add_argument("--per-send-timeout", type=int, default=30, help="Per send timeout")
    args = ap.parse_args()

    numbers_path = pathlib.Path(args.numbers)
    message_path = pathlib.Path(args.message_file)
    if not numbers_path.exists():
        raise SystemExit(f"Not found: {numbers_path}")
    if not message_path.exists():
        raise SystemExit(f"Not found: {message_path}")

    message = load_message(message_path)
    numbers = load_numbers(numbers_path, args.country, args.skip_invalid)
    if not numbers:
        raise SystemExit("No valid numbers to send.")

    print(f"Loaded {len(numbers)} recipient(s). Launching {args.browser.title()}...")
    driver = create_driver(args.browser, pathlib.Path(args.profile))
    try:
        driver.command_executor.set_timeout(30)
    except Exception:
        try:
            driver.command_executor._client_config.timeout = 30
        except Exception:
            pass

    print("Open WhatsApp Web… If prompted, scan the QR code on your phone.")
    wait_for_login(driver, total_timeout=args.login_timeout)

    success, fail = 0, 0
    for i, n in enumerate(numbers, 1):
        print(f"[{i}/{len(numbers)}] Sending to {n}…", end=" ")
        ok = send_one(driver, n, message, per_send_timeout=args.per_send_timeout)
        if ok:
            success += 1
            print("OK")
        else:
            fail += 1
            print("FAILED")
        sleep_time = max(0.0, args.sleep + random.uniform(-args.jitter, args.jitter))
        time.sleep(sleep_time)

    print(f"\nDone. Success: {success}, Failed: {fail}")
    print("Close the browser window to end the session.")

if __name__ == "__main__":
    main()
