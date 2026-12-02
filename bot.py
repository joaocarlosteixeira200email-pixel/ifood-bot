import os, re, json, datetime, urllib.parse, urllib.request
from playwright.sync_api import sync_playwright

ADDRESS = os.environ.get("ADDRESS", "Av. das Nações, 333S, Lucas do Rio Verde - MT")
TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
MIN_COUPON = 25
PCT_CAPS = {20, 30, 35, 40}
SEEN_FILE = "seen.json"
TZ = datetime.timezone(datetime.timedelta(hours=-4))


def today():
    return datetime.datetime.now(TZ).strftime("%Y-%m-%d")


def load_seen():
    try:
        with open(SEEN_FILE) as f:
            data = json.load(f)
        if data.get("date") == today():
            return data
    except Exception:
        pass
    return {"date": today(), "sent": []}


def save_seen(data):
    with open(SEEN_FILE, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def telegram(text):
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    body = urllib.parse.urlencode(
        {"chat_id": CHAT_ID, "text": text, "disable_web_page_preview": "false"}
    ).encode()
    urllib.request.urlopen(urllib.request.Request(url, data=body), timeout=30)


def try_click(page, selectors, timeout=4000):
    for sel in selectors:
        try:
            page.locator(sel).first.click(timeout=timeout)
            return True
        except Exception:
            continue
    return False


def diag(page):
    try:
        print("URL:", page.url)
        print("TITULO:", page.title())
        print("TEXTO:", page.inner_text("body", timeout=5000)[:500].replace("\n", " | "))
    except Exception as e:
        print("diag falhou:", e)


PCT_RE = r"90\s?%[\s\S]{0,40}?R\$\s?(\d{1,3})(?:,\d{2})?"


def find_coupons(text):
    found = []
    for m in re.finditer(PCT_RE, text, re.I):
        v = int(m.group(1))
        if v in PCT_CAPS:
            found.append((f"90% OFF até R$ {v}", f"pct{v}"))
    rest = re.sub(PCT_RE, " ", text, flags=re.I)
    best = 0
    for line in rest.split("\n"):
        if re.search(r"cupom|off|desconto", line, re.I):
            for m in re.finditer(r"R\$\s?(\d{1,3})(?:,\d{2})?", line):
                best = max(best, int(m.group(1)))
    if best >= MIN_COUPON:
        found.append((f"Cupom de R$ {best}", f"fixo{best}"))
    return found


def set_address(page):
    page.goto("https://www.ifood.com.br/", wait_until="domcontentloaded")
    page.wait_for_timeout(4000)
    try_click(page, ["button:has-text('Aceitar')", "button:has-text('Entendi')"], 2000)
    try_click(page, [
        "button:has-text('Informe seu endereço')",
        "button:has-text('Endereço')",
        "[data-test-id*='address']",
        "input[placeholder*='endereço' i]",
    ])
    page.wait_for_timeout(1500)
    box = page.locator("input[placeholder*='endereço' i], input[type='search'], input[type='text']").first
    box.fill(ADDRESS, timeout=15000)
    page.wait_for_timeout(3000)
    try_click(page, ["[role='option']", "li[role='option']", "ul li button", "ul li"])
    page.wait_for_timeout(2500)
    try_click(page, ["button:has-text('Confirmar')", "button:has-text('Continuar')",
                     "button:has-text('Salvar')"], 3000)
    page.wait_for_timeout(4000)


def collect(page):
    page.goto("https://www.ifood.com.br/restaurantes", wait_until="domcontentloaded")
    page.wait_for_timeout(5000)
    for _ in range(8):
        page.mouse.wheel(0, 4000)
        page.wait_for_timeout(1500)
    return page.eval_on_selector_all(
        "a[href*='/delivery/']",
        """els => els.map(a => {
            const c = a.closest('li, article') || a;
            return {href: a.href, text: c.innerText || ''};
        })""",
    )


def main():
    seen = load_seen()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(
            locale="pt-BR",
            timezone_id="America/Cuiaba",
            geolocation={"latitude": -13.0575, "longitude": -55.9042},
            permissions=["geolocation"],
            viewport={"width": 1366, "height": 900},
            user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
        )
        page = ctx.new_page()
        cards = []
        try:
            set_address(page)
            cards = collect(page)
            if not cards:
                diag(page)
        except Exception as e:
            print("ERRO:", e)
            diag(page)
        finally:
            try:
                page.screenshot(path="debug.png", full_page=False)
            except Exception:
                pass
            browser.close()

    print(f"Lojas lidas: {len(cards)}")
    done = set()
    for c in cards:
        link = c["href"].split("?")[0]
        if link in done:
            continue
        done.add(link)
        coupons = find_coupons(c["text"])
        if not coupons:
            continue
        lines = [l.strip() for l in c["text"].split("\n") if l.strip()]
        name = lines[0] if lines else link
        for label, tag in coupons:
            key = f"{link}|{tag}"
            if key in seen["sent"]:
                continue
            telegram(f"🍔 {name}\n🎟️ {label}\n{link}")
            seen["sent"].append(key)
            print("Alerta enviado:", name, label)
    save_seen(seen)


if __name__ == "__main__":
    main()
