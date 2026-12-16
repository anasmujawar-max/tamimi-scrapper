import csv
import json
import re
import time
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

SHOP_BASE = "https://shop.tamimimarkets.com"
SCROLL_STEPS = 6

ALL_CATEGORY_QUERIES = [
    "grocery", "snacks", "chocolate", "biscuits", "chips", "candy",
    "milk", "cheese", "yogurt", "butter", "labneh", "cream",
    "bread", "croissant", "rice", "pasta", "oil", "sugar", "flour",
    "tea", "coffee", "juice", "water", "soda", "chicken", "eggs", "frozen",
    "laundry", "detergent", "fabric softener", "dishwash",
    "tissues", "facial tissue", "toilet tissue", "paper towel",
    "cleaning", "disinfectant", "cleaner", "soap", "shampoo",
    "toothpaste", "baby", "diapers", "pet",
]


def parse_products_from_html(html: str, source_label: str) -> list[dict]:
    if not html or "chrome-error://chromewebdata" in html:
        return []

    soup = BeautifulSoup(html, "html.parser")
    lines = [line.strip() for line in soup.get_text("\n").splitlines() if line.strip()]
    items = []
    seen = set()

    for i, line in enumerate(lines):
        if not re.fullmatch(r"\d+\.\d{2}", line):
            continue

        price = float(line)
        if price <= 0:
            continue

        brand_idx = i + 1
        title_idx = i + 2

        if (
            title_idx < len(lines)
            and lines[title_idx].startswith("-")
            and lines[title_idx].endswith("%")
        ):
            brand_idx = i + 2
            title_idx = i + 3

        if title_idx >= len(lines):
            continue

        brand = lines[brand_idx]
        title = lines[title_idx]

        if re.fullmatch(r"\d+\.\d{2}", brand) or re.fullmatch(r"\d+\.\d{2}", title):
            continue
        if len(brand) > 80 or len(title) > 160:
            continue

        key = (brand.lower(), title.lower(), price)
        if key not in seen:
            seen.add(key)
            items.append({
                "source": source_label,
                "brand": brand,
                "name": title,
                "price_sar": price,
            })

    return items


def load_url_safely(page, url: str, attempts: int = 2) -> bool:
    for attempt in range(1, attempts + 1):
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=45000)
            time.sleep(3.5)
            current = page.url or ""
            if "chrome-error://" not in current:
                return True
        except Exception as exc:
            msg = str(exc)
            if "chrome-error://" in msg and attempt < attempts:
                time.sleep(2.5)
                continue
        if attempt < attempts:
            time.sleep(2.5)
    return False


def scrape_query(page, query: str, idx: int, total: int) -> list[dict]:
    url = f"{SHOP_BASE}/search?q={query.replace(' ', '%20')}"
    print(f"[{idx}/{total}] Scraping '{query}' -> {url}")

    ok = load_url_safely(page, url, attempts=2)
    if not ok:
        print(f"   Skipped '{query}' (browser hit error page / timeout)")
        return []

    for _ in range(SCROLL_STEPS):
        try:
            page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            time.sleep(1.2)
            btn = page.locator("button:has-text('Load More'), button:has-text('Show More')").first
            if btn.is_visible(timeout=400):
                btn.click()
                time.sleep(1.5)
        except Exception:
            pass

    return parse_products_from_html(page.content(), query)


def main() -> None:
    all_products = []
    global_seen = set()

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled"],
        )
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 900},
        )
        page = context.new_page()

        # Warm up on homepage first
        load_url_safely(page, SHOP_BASE, attempts=2)

        total = len(ALL_CATEGORY_QUERIES)
        for idx, query in enumerate(ALL_CATEGORY_QUERIES, start=1):
            items = scrape_query(page, query, idx, total)
            added = 0
            for item in items:
                key = (item["brand"].lower(), item["name"].lower(), item["price_sar"])
                if key not in global_seen:
                    global_seen.add(key)
                    all_products.append(item)
                    added += 1
            print(f"   +{added} new unique items (total: {len(all_products)})")
            time.sleep(1.5)

        browser.close()

    with open("tamimi_products.json", "w", encoding="utf-8") as f:
        json.dump(all_products, f, indent=2, ensure_ascii=False)

    with open("tamimi_products.csv", "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=["source", "brand", "name", "price_sar"])
        writer.writeheader()
        writer.writerows(all_products)

    print(f"DONE! Saved {len(all_products)} unique products to tamimi_products.json and tamimi_products.csv.")


if __name__ == "__main__":
    main()
