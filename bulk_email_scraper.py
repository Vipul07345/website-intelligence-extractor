import re
import csv
import json
import time
import random
import logging
import datetime
import argparse
import requests
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup
from concurrent.futures import ThreadPoolExecutor, as_completed
from tqdm import tqdm

try:
    from pyairtable import Api
except ImportError:
    Api = None

# ── Config ─────────────────────────────────────────────────────────────────────

EMAIL_REGEX = re.compile(
    r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"
)

CONTACT_PATHS = [
    "/contact", "/contact-us", "/contactus",
    "/about",   "/about-us",   "/aboutus",
    "/team",    "/our-team",   "/meet-the-team",
    "/leadership", "/management", "/people",
    "/staff",   "/executives", "/founders",
    "/reach-us", "/get-in-touch", "/connect",
    "/info",    "/impressum",  "/legal",
]

IGNORE_EMAIL_DOMAINS = {
    "example.com", "domain.com", "yourdomain.com",
    "email.com", "mail.com", "test.com",
    "sentry.io", "wixpress.com", "squarespace.com",
    "gmail.com", "yahoo.com", "hotmail.com", "outlook.com",
    "aol.com", "icloud.com", "rive.app", "teamwork.com"
}

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:123.0) Gecko/20100101 Firefox/123.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.3 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
]

TIMEOUT = 12
DELAY_RANGE = (0.5, 1.5)   # seconds between requests per thread

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)


# ── Helpers ────────────────────────────────────────────────────────────────────

def get(url: str, timeout: int = TIMEOUT) -> requests.Response | None:
    headers = {
        "User-Agent": random.choice(USER_AGENTS),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Sec-Ch-Ua": '"Chromium";v="122", "Not(A:Brand";v="24", "Google Chrome";v="122"',
        "Sec-Ch-Ua-Mobile": "?0",
        "Sec-Ch-Ua-Platform": '"Windows"',
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none",
        "Sec-Fetch-User": "?1",
        "Upgrade-Insecure-Requests": "1"
    }
    try:
        r = requests.get(url, headers=headers, timeout=timeout, allow_redirects=True)
        r.raise_for_status()
        return r
    except requests.exceptions.SSLError:
        try:
            import urllib3
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
            r = requests.get(url, headers=headers, timeout=timeout, allow_redirects=True, verify=False)
            r.raise_for_status()
            return r
        except Exception:
            return None
    except Exception:
        return None


OBFUSCATED_EMAIL_REGEX = re.compile(
    r"\b[A-Za-z0-9._%+\-]+\s*(?:\[at\]|\(at\)|@)\s*[A-Za-z0-9.\-]+\s*(?:\[dot\]|\(dot\)|\.)\s*[A-Za-z]{2,}\b",
    re.IGNORECASE
)

IGNORE_JS_DOMAINS = {
    "google-analytics.com", "googletagmanager.com", "facebook.net",
    "doubleclick.net", "hotjar.com", "crisp.chat", "intercom.io",
    "segment.com", "clarity.ms", "fontawesome.com", "recaptcha.net",
    "cloudflare.com", "sentry.io"
}


def decode_cloudflare_email(cf_hex: str) -> str:
    try:
        k = int(cf_hex[:2], 16)
        return "".join(chr(int(cf_hex[i:i+2], 16) ^ k) for i in range(2, len(cf_hex), 2))
    except Exception:
        return ""


def extract_emails_from_text(text: str) -> set[str]:
    found = EMAIL_REGEX.findall(text)
    clean = set()
    for e in found:
        e = e.lower().strip(".")
        domain = e.split("@")[-1]
        if domain not in IGNORE_EMAIL_DOMAINS and "." in domain:
            clean.add(e)

    # De-obfuscate [at] / (at) / [dot]
    obfuscated = OBFUSCATED_EMAIL_REGEX.findall(text)
    for e in obfuscated:
        de_obs = e.lower().replace(" ", "").replace("[at]", "@").replace("(at)", "@").replace("[dot]", ".").replace("(dot)", ".")
        if "@" in de_obs:
            domain = de_obs.split("@")[-1]
            if domain not in IGNORE_EMAIL_DOMAINS and "." in domain:
                clean.add(de_obs)

    return clean


SOCIAL_PLATFORMS = {
    "linkedin": r"https?://(?:www\.)?linkedin\.com/(?:in|company|school)/[A-Za-z0-9%_\-]+/?",
    "facebook": r"https?://(?:www\.)?facebook\.com/[A-Za-z0-9._\-]+/?",
    "instagram": r"https?://(?:www\.)?instagram\.com/[A-Za-z0-9._\-]+/?",
    "twitter": r"https?://(?:www\.)?(?:twitter\.com|x\.com)/[A-Za-z0-9_]+/?",
    "youtube": r"https?://(?:www\.)?youtube\.com/(?:@|[c]|user|channel)/[A-Za-z0-9._\-]+/?",
    "github": r"https?://(?:www\.)?github\.com/[A-Za-z0-9._\-]+/?",
    "tiktok": r"https?://(?:www\.)?tiktok\.com/@[A-Za-z0-9._\-]+/?",
}

IGNORE_SOCIAL_PATHS = [
    "sharer", "share", "intent/tweet", "dialog", "plugins", "p/", "tr", "policies",
    "privacy", "terms", "about", "help", "login", "signup"
]


def extract_social_links_from_text(text: str) -> dict[str, set[str]]:
    """Extract social links directly from arbitrary text or JS code (handling escaped slashes)."""
    social: dict[str, set[str]] = {p: set() for p in SOCIAL_PLATFORMS}
    clean_text = text.replace("\\/", "/")
    for platform, pattern in SOCIAL_PLATFORMS.items():
        rx = re.compile(pattern, re.IGNORECASE)
        for match in rx.findall(clean_text):
            l_lower = match.lower()
            if not any(ign in l_lower for ign in IGNORE_SOCIAL_PATHS):
                clean_link = match.split("?")[0].rstrip("/")
                if clean_link.count("/") >= 3:
                    social[platform].add(clean_link)
    return social


def extract_social_links_from_html(html: str, base_url: str) -> dict[str, set[str]]:
    social = extract_social_links_from_text(html)
    soup = BeautifulSoup(html, "lxml")
    
    candidates = set()
    for tag in soup.find_all("a", href=True):
        href = urljoin(base_url, tag["href"].strip())
        candidates.add(href)
    
    for platform, pattern in SOCIAL_PLATFORMS.items():
        rx = re.compile(pattern, re.IGNORECASE)
        for link in candidates:
            if rx.search(link):
                l_lower = link.lower()
                if not any(ign in l_lower for ign in IGNORE_SOCIAL_PATHS):
                    clean_link = link.split("?")[0].rstrip("/")
                    if clean_link.count("/") >= 3:
                        social[platform].add(clean_link)
    return social


def extract_emails_from_html(html: str) -> set[str]:
    emails = extract_emails_from_text(html)
    soup = BeautifulSoup(html, "lxml")

    # 1. mailto: links
    for tag in soup.find_all("a", href=True):
        href = tag["href"]
        if href.startswith("mailto:"):
            addr = href.replace("mailto:", "").split("?")[0].strip().lower()
            if "@" in addr:
                domain = addr.split("@")[-1]
                if domain not in IGNORE_EMAIL_DOMAINS and "." in domain:
                    emails.add(addr)

    # 2. Cloudflare email protection tags
    for tag in soup.find_all(attrs={"data-cfemail": True}):
        decoded = decode_cloudflare_email(tag["data-cfemail"])
        if "@" in decoded:
            domain = decoded.split("@")[-1]
            if domain not in IGNORE_EMAIL_DOMAINS and "." in domain:
                emails.add(decoded.lower())

    # 3. Cloudflare email protection href links
    for tag in soup.find_all("a", href=True):
        if "/cdn-cgi/l/email-protection#" in tag["href"]:
            cf_hex = tag["href"].split("#")[-1]
            decoded = decode_cloudflare_email(cf_hex)
            if "@" in decoded:
                domain = decoded.split("@")[-1]
                if domain not in IGNORE_EMAIL_DOMAINS and "." in domain:
                    emails.add(decoded.lower())

    return emails


def clean_phone_number(p: str) -> str | None:
    if not p:
        return None
    p = p.strip()
    p = re.sub(r"^(tel:|phone:|call:)", "", p, flags=re.I).strip()
    digits = re.sub(r"[^\d+]", "", p)

    if digits.startswith("00"):
        digits = "+" + digits[2:]

    if digits.startswith("0") and not digits.startswith("+"):
        pure_zero = digits[1:]
        if len(pure_zero) == 10:
            digits = "+91" + pure_zero

    if not digits.startswith("+"):
        if len(digits) == 10 and digits[0] in "6789":
            digits = "+91" + digits
        elif len(digits) == 10 and digits[0] in "23456789":
            digits = "+1" + digits
        elif len(digits) == 11 and digits.startswith("1"):
            digits = "+" + digits
        elif len(digits) == 12 and digits.startswith("91"):
            digits = "+" + digits
        elif len(digits) == 11 and digits.startswith("44"):
            digits = "+" + digits
        else:
            return None

    pure = digits[1:]
    DUMMY_PHONE_NUMS = ["2597462153", "26921562148", "310259121563", "1234567890", "0000000000"]
    if any(d in pure for d in DUMMY_PHONE_NUMS):
        return None

    if 7 <= len(pure) <= 15:
        if not re.match(r"^(19|20)\d{2}(0[1-9]|1[0-2])", pure):
            if len(pure) == 11 and pure.startswith("1"):
                return f"+1 ({pure[1:4]}) {pure[4:7]}-{pure[7:]}"
            elif len(pure) == 12 and pure.startswith("91"):
                return f"+91 {pure[2:7]} {pure[7:]}"
            return digits
    return None


ADDRESS_KEYWORDS = [
    "complex", "building", "street", "st", "avenue", "ave", "road", "rd",
    "nagar", "dilsukhnagar", "hyderabad", "telangana", "500060", "suite", "ste",
    "floor", "po box", "zip", "postal", "vancouver", "toronto", "london",
    "new york", "bengaluru", "mumbai", "delhi", "chennai", "kolkata", "pune",
    "ahmedabad", "gurgaon", "noida", "sector", "colony", "marg", "chowk",
    "kamala", "croma", "gajam", "india", "usa", "uk", "canada"
]


def extract_phones_and_addresses_from_html(html: str) -> tuple[set[str], set[str]]:
    phones = set()
    addresses = set()
    soup = BeautifulSoup(html, "lxml")

    # 1. tel: links
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith("tel:"):
            c = clean_phone_number(href.replace("tel:", "").split("?")[0])
            if c:
                phones.add(c)

    # 2. JSON-LD Schema.org
    for tag in soup.find_all("script", type="application/ld+json"):
        if not tag.string:
            continue
        try:
            data = json.loads(tag.string)
            def find_data(obj):
                if isinstance(obj, dict):
                    if obj.get("@type") in ("PostalAddress", "Place") or "addressLocality" in obj or "streetAddress" in obj:
                        parts = [obj.get("streetAddress"), obj.get("addressLocality"), obj.get("addressRegion"), obj.get("postalCode"), obj.get("addressCountry")]
                        clean_parts = [str(p).strip() for p in parts if p]
                        if clean_parts:
                            addresses.add(", ".join(clean_parts))
                    for k, v in obj.items():
                        if k in ("telephone", "phone", "fax") and isinstance(v, str):
                            c = clean_phone_number(v)
                            if c:
                                phones.add(c)
                        elif k in ("address", "location") and isinstance(v, str):
                            addresses.add(v.strip())
                        else:
                            find_data(v)
                elif isinstance(obj, list):
                    for item in obj:
                        find_data(item)
            find_data(data)
        except Exception:
            pass

    # 3. HTML containers matching contact/info/footer/header/office/media classes/IDs
    for tag in soup.find_all(["div", "p", "span", "address", "li", "td", "h4", "h5"]):
        cls_id = (tag.get("class", []) if isinstance(tag.get("class"), list) else []) + [tag.get("id", "")]
        cls_str = " ".join(str(x) for x in cls_id).lower()
        txt = tag.get_text(" ", strip=True)

        if any(k in cls_str for k in ["info", "call", "header", "footer", "contact", "phone", "media", "top", "wrapper"]):
            for match in re.findall(r"(?:\+?\d{1,4}[-.\s]?)?\(?\d{2,5}\)?[-.\s]?\d{3,4}[-.\s]?\d{3,4}\b", txt):
                c = clean_phone_number(match)
                if c:
                    phones.add(c)

        if any(k in cls_str for k in ["address", "location", "footer", "header", "office", "contact", "info", "wrapper"]):
            clean_txt = re.sub(r"^(Office Address|Address|Location|Our Location)\s*:\s*", "", txt, flags=re.I).strip()
            if any(kw in clean_txt.lower() for kw in ADDRESS_KEYWORDS):
                if 15 <= len(clean_txt) <= 250 and not any(ign in clean_txt.lower() for ign in ["privacy", "terms", "cookie", "copyright", "all rights", "subscribe", "newsletter", "working hours", "weekdays"]):
                    addresses.add(clean_txt)

    clean_addresses = set()
    IGNORE_ADDRESS_PATTERNS = [
        "street-address", "addresslocality", "addressregion", "postalcode", "addresscountry",
        "hours", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
        "dancing street", "huyi", "lorem", "ipsum", "select subject", "submit message",
        "hiring", "support engineer", "leave a message", "ready to help", "explore what we offer",
        "what industries", "can shellx", "helps the clients", "recaptiualize", "metrics",
        "content", "communities", "web-enabled", "strategy", "experience", "blog list", "home blog",
        "categories", "navigation", "menu", "search here", "read more"
    ]
    seen_normalized = set()
    for addr in addresses:
        addr = addr.strip()
        addr = re.sub(r"^(our office address|office address|our location|location|address)\s*:\s*", "", addr, flags=re.I).strip()
        l_addr = addr.lower()
        if "?" in addr or (":" in addr and "office" not in l_addr):
            continue
        if any(ign in l_addr for ign in IGNORE_ADDRESS_PATTERNS):
            continue
        if addr.startswith("Contact "):
            addr = addr[8:].strip()

        norm = re.sub(r"[^\w]", "", l_addr)
        if norm not in seen_normalized and len(addr) >= 10:
            seen_normalized.add(norm)
            clean_addresses.add(addr)

    return phones, clean_addresses


def extract_phones_and_addresses_from_js(js_text: str) -> tuple[set[str], set[str]]:
    phones = set()
    addresses = set()

    loc_matches = re.findall(r'(?:location|address)\s*:\s*"([^"]{3,120})"', js_text, re.I)
    for loc in loc_matches:
        if not any(ign in loc.lower() for ign in ["http", "pop", "react", "window", "null", "undefined", "function", ".png", ".jpg", ".svg", ".css", ".js"]):
            addresses.add(loc.strip())

    phone_matches = re.findall(r'(?:phone|telephone|mobile|call)\s*:\s*"([^"]{5,30})"', js_text, re.I)
    for ph in phone_matches:
        c = clean_phone_number(ph)
        if c:
            phones.add(c)

    return phones, addresses


def extract_js_script_urls(html: str, base_url: str) -> list[str]:
    """Find JavaScript bundle URLs referenced in HTML <script src="..."> tags."""
    soup = BeautifulSoup(html, "lxml")
    script_urls = []
    base_domain = urlparse(base_url).netloc

    for tag in soup.find_all("script", src=True):
        src = tag["src"].strip()
        full_url = urljoin(base_url, src)
        parsed = urlparse(full_url)

        if any(ign in parsed.netloc for ign in IGNORE_JS_DOMAINS):
            continue

        if parsed.netloc == base_domain or src.startswith("/") or src.startswith("."):
            script_urls.append(full_url)

    return list(set(script_urls))


def get_sitemap_urls(base_url: str) -> list[str]:
    """Fetch /sitemap.xml and /sitemap_index.xml, return list of page URLs."""
    urls = []
    for path in ["/sitemap.xml", "/sitemap_index.xml", "/sitemap/sitemap.xml"]:
        r = get(base_url.rstrip("/") + path)
        if not r:
            continue
        try:
            root = ET.fromstring(r.content)
            ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
            # Sitemap index → fetch each child sitemap
            for loc in root.findall(".//sm:sitemap/sm:loc", ns):
                child = get(loc.text.strip())
                if child:
                    try:
                        child_root = ET.fromstring(child.content)
                        for u in child_root.findall(".//sm:url/sm:loc", ns):
                            urls.append(u.text.strip())
                    except Exception:
                        pass
            # Regular sitemap
            for loc in root.findall(".//sm:url/sm:loc", ns):
                urls.append(loc.text.strip())
        except Exception:
            pass
        if urls:
            break
    return urls


CONTACT_KEYWORDS = [
    "contact", "about", "team", "people", "leadership", "staff", "reach",
    "connect", "impressum", "legal", "touch", "help", "support", "founder"
]


def get_dynamic_contact_links(html: str, base_url: str) -> list[str]:
    """Find links in HTML anchor tags whose text or href indicates a contact/about page."""
    soup = BeautifulSoup(html, "lxml")
    domain = urlparse(base_url).netloc
    found_urls = []

    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        text = a.get_text().strip().lower()
        full_url = urljoin(base_url, href).split("#")[0]
        parsed = urlparse(full_url)

        if parsed.netloc == domain and parsed.scheme in ("http", "https"):
            l_href = href.lower()
            if any(kw in text or kw in l_href for kw in CONTACT_KEYWORDS):
                found_urls.append(full_url)

    seen = set()
    unique = []
    for u in found_urls:
        if u not in seen and u.rstrip("/") != base_url.rstrip("/"):
            seen.add(u)
            unique.append(u)
    return unique[:15]


def get_internal_links(html: str, base_url: str, limit: int = 30) -> list[str]:
    """Extract internal page links from HTML."""
    soup = BeautifulSoup(html, "lxml")
    domain = urlparse(base_url).netloc
    links = []
    for a in soup.find_all("a", href=True):
        href = urljoin(base_url, a["href"])
        parsed = urlparse(href)
        if parsed.netloc == domain and parsed.scheme in ("http", "https"):
            links.append(href.split("#")[0])
    # Deduplicate preserving order
    seen = set()
    unique = []
    for l in links:
        if l not in seen:
            seen.add(l)
            unique.append(l)
    return unique[:limit]


# ── Core scraper ───────────────────────────────────────────────────────────────

def scrape_domain(website: str, depth: int = 2, record_id: str = None) -> dict:
    """
    Scrape one website for all email addresses, phone numbers, locations, and social media links.
    Returns dict: {website, timestamp, time_taken_sec, emails, phones, addresses, social_links, pages_crawled, status, record_id}
    """
    start_time = time.time()
    scraped_timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    base = website.rstrip("/")
    parsed = urlparse(base)
    if not parsed.scheme:
        base = "https://" + base
        parsed = urlparse(base)

    all_emails: set[str] = set()
    all_phones: set[str] = set()
    all_addresses: set[str] = set()
    all_social: dict[str, set[str]] = {p: set() for p in SOCIAL_PLATFORMS}
    crawled: set[str] = set()
    js_crawled: set[str] = set()

    def fetch_and_extract(url: str):
        if url in crawled:
            return
        crawled.add(url)
        time.sleep(random.uniform(*DELAY_RANGE))
        r = get(url)
        if r and "text" in r.headers.get("Content-Type", ""):
            all_emails.update(extract_emails_from_html(r.text))
            site_phones, site_addrs = extract_phones_and_addresses_from_html(r.text)
            all_phones.update(site_phones)
            all_addresses.update(site_addrs)

            site_soc = extract_social_links_from_html(r.text, base)
            for p, links in site_soc.items():
                all_social[p].update(links)

            # Extract & scan referenced JavaScript bundle files (for SPAs / React / Vue / Vite)
            js_urls = extract_js_script_urls(r.text, base)
            for js_url in js_urls:
                if js_url not in js_crawled:
                    js_crawled.add(js_url)
                    js_r = get(js_url)
                    if js_r and js_r.status_code == 200:
                        all_emails.update(extract_emails_from_text(js_r.text))
                        js_phones, js_addrs = extract_phones_and_addresses_from_js(js_r.text)
                        all_phones.update(js_phones)
                        all_addresses.update(js_addrs)

                        js_soc = extract_social_links_from_text(js_r.text)
                        for p, links in js_soc.items():
                            all_social[p].update(links)

    # 1. Homepage & domain fallback
    homepage_r = get(base)
    if not homepage_r and not parsed.netloc.startswith("www."):
        alt_base = f"https://www.{parsed.netloc}"
        alt_r = get(alt_base)
        if alt_r:
            base = alt_base
            homepage_r = alt_r

    if homepage_r and "text" in homepage_r.headers.get("Content-Type", ""):
        crawled.add(base)
        all_emails.update(extract_emails_from_html(homepage_r.text))
        hp_phones, hp_addrs = extract_phones_and_addresses_from_html(homepage_r.text)
        all_phones.update(hp_phones)
        all_addresses.update(hp_addrs)

        site_soc = extract_social_links_from_html(homepage_r.text, base)
        for p, links in site_soc.items():
            all_social[p].update(links)

        js_urls = extract_js_script_urls(homepage_r.text, base)
        for js_url in js_urls:
            if js_url not in js_crawled:
                js_crawled.add(js_url)
                js_r = get(js_url)
                if js_r and js_r.status_code == 200:
                    all_emails.update(extract_emails_from_text(js_r.text))
                    js_phones, js_addrs = extract_phones_and_addresses_from_js(js_r.text)
                    all_phones.update(js_phones)
                    all_addresses.update(js_addrs)

                    js_soc = extract_social_links_from_text(js_r.text)
                    for p, links in js_soc.items():
                        all_social[p].update(links)

        # 2. Dynamic contact links found directly in homepage HTML
        dynamic_contacts = get_dynamic_contact_links(homepage_r.text, base)
        for d_url in dynamic_contacts:
            fetch_and_extract(d_url)
    else:
        fetch_and_extract(base)

    # 3. Sitemap URLs — prioritise contact/about pages
    sitemap_urls = get_sitemap_urls(base)
    priority_urls = [u for u in sitemap_urls if any(
        kw in u.lower() for kw in ["contact", "about", "team", "people", "leadership", "staff"]
    )]
    for url in priority_urls[:20]:
        fetch_and_extract(url)

    # 4. Known contact paths
    for path in CONTACT_PATHS:
        fetch_and_extract(base + path)

    # 5. Crawl internal links found on homepage (if depth >= 2)
    if depth >= 2:
        r = get(base)
        if r:
            internal = get_internal_links(r.text, base, limit=40)
            for url in internal[:20]:
                fetch_and_extract(url)

    status = "ok" if (all_emails or all_phones or all_addresses or any(all_social.values())) else "no_data"
    social_formatted = {p: ", ".join(sorted(links)) for p, links in all_social.items()}

    # Clean and limit addresses to top 3 unique concise locations (longest/most detailed first)
    clean_addrs = []
    seen_norm = set()
    for a in sorted(all_addresses, key=len, reverse=True):
        clean_a = re.sub(r"^(our office address|office address|our location|location|address)\s*:?\s*", "", a, flags=re.I).strip()
        norm = re.sub(r"[^\w]", "", clean_a.lower())
        if norm not in seen_norm:
            seen_norm.add(norm)
            clean_addrs.append(clean_a)

    elapsed_sec = round(time.time() - start_time, 2)

    return {
        "website": website,
        "timestamp": scraped_timestamp,
        "time_taken_sec": elapsed_sec,
        "emails": sorted(all_emails),
        "phones": sorted(all_phones),
        "addresses": clean_addrs[:3],
        "social_links": social_formatted,
        "pages_crawled": len(crawled),
        "status": status,
        "record_id": record_id,
    }


# ── Main ───────────────────────────────────────────────────────────────────────

def load_urls(path: str) -> list[str]:
    urls = []
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        # Accept column named 'website', 'url', 'domain', or first column
        fieldnames = reader.fieldnames or []
        col = next(
            (c for c in fieldnames if c.lower() in ("website", "url", "domain")),
            fieldnames[0] if fieldnames else None,
        )
        for row in reader:
            val = row.get(col, "").strip()
            if val:
                if not val.startswith("http"):
                    val = "https://" + val
                urls.append(val)
    return urls


def load_urls_from_airtable(api_key: str, base_id: str, table_name: str, column_name: str = "Website") -> list[tuple[str, str]]:
    if not Api:
        log.error("pyairtable is not installed. Run 'pip install pyairtable'")
        return []
    
    log.info(f"Fetching URLs from Airtable: Base={base_id}, Table={table_name}")
    try:
        api = Api(api_key)
        table = api.table(base_id, table_name)
        records = table.all()
        data = []
        for record in records:
            val = record["fields"].get(column_name, "").strip()
            if val:
                if not val.startswith("http"):
                    val = "https://" + val
                data.append((val, record["id"]))
        return data
    except Exception as e:
        log.error(f"Error fetching from Airtable: {e}")
        return []


def update_airtable_record(api_key: str, base_id: str, table_name: str, record_id: str, result: dict):
    if not Api or not record_id:
        return
    
    try:
        api = Api(api_key)
        table = api.table(base_id, table_name)
        
        fields = {}
        emails = result.get("emails", [])
        for i, email in enumerate(emails[:3]):
            fields[f"email_website{i+1}"] = email

        phones = result.get("phones", [])
        if phones:
            fields["phone_website"] = ", ".join(phones)

        addresses = result.get("addresses", [])
        if addresses:
            fields["address_website"] = " | ".join(addresses)
        
        if fields:
            table.update(record_id, fields)
            log.info(f"Updated Airtable record {record_id} with scraped data")
    except Exception as e:
        log.error(f"Error updating Airtable record {record_id}: {e}")


def save_results(results: list[dict], path: str):
    platforms = ["linkedin", "facebook", "instagram", "twitter", "youtube", "github", "tiktok"]
    headers = ["timestamp", "website", "email", "phone", "address"] + platforms + ["pages_crawled", "time_taken_sec", "status"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        for r in results:
            ts = r.get("timestamp", "")
            time_sec = r.get("time_taken_sec", "")
            soc = r.get("social_links", {})
            soc_cols = [soc.get(p, "") for p in platforms]
            phone_str = ", ".join(r.get("phones", []))
            addr_str = " | ".join(r.get("addresses", []))
            if r.get("emails"):
                for email in r["emails"]:
                    writer.writerow([ts, r["website"], email, phone_str, addr_str] + soc_cols + [r["pages_crawled"], time_sec, r["status"]])
            else:
                writer.writerow([ts, r["website"], "", phone_str, addr_str] + soc_cols + [r["pages_crawled"], time_sec, r["status"]])
    log.info(f"Saved → {path}")


def save_emails_only(results: list[dict], path: str):
    """Save a clean flat list of unique emails."""
    all_emails = sorted({e for r in results for e in r["emails"]})
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["email"])
        for e in all_emails:
            writer.writerow([e])
    return len(all_emails)


def main():
    parser = argparse.ArgumentParser(description="Bulk Email & Social Media Scraper")
    parser.add_argument("--url",     help="Single website URL to scrape (e.g. --url qubitbotsai.com)")
    parser.add_argument("--input",   default="urls.csv",    help="Input CSV with website URLs")
    parser.add_argument("--output",  default="emails.csv",  help="Output CSV (website + email + social links)")
    parser.add_argument("--flat",    default="emails_flat.csv", help="Flat unique email list CSV")
    parser.add_argument("--threads", type=int, default=8,   help="Concurrent threads (default 8)")
    parser.add_argument("--depth",   type=int, default=2,   help="Crawl depth (1=homepage+contacts, 2=+internal links)")
    
    # Airtable Args
    parser.add_argument("--airtable-key", help="Airtable API Key (Personal Access Token)")
    parser.add_argument("--airtable-base", help="Airtable Base ID")
    parser.add_argument("--airtable-table", help="Airtable Table Name")
    parser.add_argument("--airtable-col", default="Website", help="Airtable Column Name for URLs (default: Website)")
    parser.add_argument("--write-back", action="store_true", help="Write results back to Airtable")
    
    args = parser.parse_args()

    if args.url:
        u = args.url.strip()
        if not u.startswith("http"):
            u = "https://" + u
        data = [(u, None)]
        source = f"Single URL ({u})"
    elif args.airtable_key and args.airtable_base and args.airtable_table:
        data = load_urls_from_airtable(args.airtable_key, args.airtable_base, args.airtable_table, args.airtable_col)
        source = f"Airtable ({args.airtable_table})"
    else:
        urls = load_urls(args.input)
        data = [(url, None) for url in urls]
        source = args.input

    log.info(f"Loaded {len(data)} websites from {source}")
    log.info(f"Running with {args.threads} threads, depth={args.depth}")

    results = []
    with ThreadPoolExecutor(max_workers=args.threads) as pool:
        futures = {pool.submit(scrape_domain, url, args.depth, rid): url for url, rid in data}
        for future in tqdm(as_completed(futures), total=len(futures), desc="Scraping"):
            try:
                result = future.result()
                results.append(result)
                
                # Write back to Airtable if requested
                if args.write_back and result["record_id"] and (result["emails"] or result.get("phones") or result.get("addresses")):
                    update_airtable_record(
                        args.airtable_key, 
                        args.airtable_base, 
                        args.airtable_table, 
                        result["record_id"], 
                        result
                    )
                
                found = len(result["emails"])
                p_found = len(result.get("phones", []))
                a_found = len(result.get("addresses", []))
                dur = result.get("time_taken_sec", 0)
                if found or p_found or a_found:
                    log.info(f"✓ {result['website']} → {found} email(s), {p_found} phone(s), {a_found} address(es) [Time: {dur}s]")
                else:
                    log.info(f"✗ {result['website']} → no data [Time: {dur}s]")
            except Exception as e:
                url = futures[future]
                log.warning(f"✗ {url} → error: {e}")
                results.append({"website": url, "emails": [], "pages_crawled": 0, "status": "error", "time_taken_sec": 0})

    save_results(results, args.output)
    total = save_emails_only(results, args.flat)

    successful = sum(1 for r in results if r["emails"])
    log.info("─" * 50)
    log.info(f"Done. {successful}/{len(data)} sites had emails.")
    log.info(f"Total unique emails: {total}")
    log.info(f"Results: {args.output}")
    log.info(f"Flat list: {args.flat}")


if __name__ == "__main__":
    main()
