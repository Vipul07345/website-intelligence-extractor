import time
import random
import datetime
import requests
import logging
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup

from config import REQUEST_TIMEOUT, DELAY_RANGE, USER_AGENTS, WAF_HEADERS
from extractors import (
    extract_emails_from_html, extract_emails_from_text,
    extract_phones_from_html, extract_phones_from_js,
    extract_addresses_from_html, extract_addresses_from_js,
    extract_social_links_from_html, extract_social_links_from_text
)
from extractors.whois_extractor import get_domain_whois_info
from extractors.markdown_extractor import convert_html_to_markdown

log = logging.getLogger(__name__)

CONTACT_PATHS = [
    "/contact", "/contact-us", "/contactus",
    "/about", "/about-us", "/aboutus",
    "/team", "/our-team", "/leadership",
]

CONTACT_KEYWORDS = [
    "contact", "about", "team", "people", "leadership", "staff", "reach",
    "connect", "impressum", "legal", "touch", "help", "support"
]


def get_http(url: str, timeout: int = REQUEST_TIMEOUT) -> requests.Response | None:
    """Execute GET request with rotated User-Agents, WAF headers, and fast timeout."""
    headers = dict(WAF_HEADERS)
    headers["User-Agent"] = random.choice(USER_AGENTS)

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


def extract_js_script_urls(html: str, base_url: str) -> list[str]:
    """Find all external .js bundle URLs referenced in HTML."""
    soup = BeautifulSoup(html, "lxml")
    js_urls = []
    for script in soup.find_all("script", src=True):
        src = script.get("src")
        if src and (".js" in src or "static" in src or "chunks" in src):
            js_urls.append(urljoin(base_url, src))
    return js_urls[:5]


def find_contact_links(html: str, base_url: str) -> list[str]:
    """Discover internal contact/about page URLs from home page HTML."""
    soup = BeautifulSoup(html, "lxml")
    found_urls = []
    for a in soup.find_all("a", href=True):
        href = a.get("href")
        text = a.get_text(strip=True).lower()
        full_url = urljoin(base_url, href)

        if urlparse(full_url).netloc == urlparse(base_url).netloc:
            l_href = href.lower()
            if any(kw in text or kw in l_href for kw in CONTACT_KEYWORDS):
                found_urls.append(full_url)

    seen = set()
    unique = []
    for u in found_urls:
        if u not in seen and u.rstrip("/") != base_url.rstrip("/"):
            seen.add(u)
            unique.append(u)
    return unique[:10]


def scrape_website(item: dict, depth: int = 2) -> dict:
    """
    Scrape a website domain for emails, phones, addresses, social links, WHOIS details, and homepage Markdown.
    `item` dict contains: {"id": db_id, "url": target_url, "domain": target_domain}
    """
    start_time = time.time()
    scraped_timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    db_id = item.get("id")
    website = item.get("url")
    domain = item.get("domain", "")

    base = website.rstrip("/")
    parsed = urlparse(base)
    if not parsed.scheme:
        base = "https://" + base
        parsed = urlparse(base)

    all_emails: set[str] = set()
    all_phones: set[str] = set()
    all_addresses: set[str] = set()
    all_social: dict[str, set[str]] = {p: set() for p in ["linkedin", "facebook", "instagram", "twitter", "youtube", "github", "tiktok"]}
    crawled: set[str] = set()
    js_crawled: set[str] = set()
    error_msg = None
    homepage_markdown = ""

    # Fetch WHOIS domain metadata (creation date, expiration date, age in years)
    whois_info = get_domain_whois_info(domain or parsed.netloc)

    def fetch_and_extract(url: str):
        nonlocal homepage_markdown
        if url in crawled:
            return
        crawled.add(url)
        time.sleep(random.uniform(*DELAY_RANGE))
        r = get_http(url)
        if r and "text" in r.headers.get("Content-Type", ""):
            # Extract homepage markdown text from the main homepage
            if not homepage_markdown and url.rstrip("/") == base.rstrip("/"):
                homepage_markdown = convert_html_to_markdown(r.text)

            all_emails.update(extract_emails_from_html(r.text))
            all_phones.update(extract_phones_from_html(r.text))
            all_addresses.update(extract_addresses_from_html(r.text))

            site_soc = extract_social_links_from_html(r.text, base)
            for p, links in site_soc.items():
                all_social[p].update(links)

            # Scan JS script bundles (for SPA / React / Vue)
            js_urls = extract_js_script_urls(r.text, base)
            for js_url in js_urls:
                if js_url not in js_crawled:
                    js_crawled.add(js_url)
                    js_r = get_http(js_url)
                    if js_r and js_r.status_code == 200:
                        all_emails.update(extract_emails_from_text(js_r.text))
                        all_phones.update(extract_phones_from_js(js_r.text))
                        all_addresses.update(extract_addresses_from_js(js_r.text))
                        js_soc = extract_social_links_from_text(js_r.text)
                        for p, links in js_soc.items():
                            all_social[p].update(links)

    # 1. Scrape Homepage
    homepage_r = get_http(base)
    if not homepage_r and not parsed.netloc.startswith("www."):
        alt_base = f"https://www.{parsed.netloc}"
        alt_r = get_http(alt_base)
        if alt_r:
            base = alt_base
            homepage_r = alt_r

    if homepage_r and "text" in homepage_r.headers.get("Content-Type", ""):
        crawled.add(base)
        if not homepage_markdown:
            homepage_markdown = convert_html_to_markdown(homepage_r.text)

        all_emails.update(extract_emails_from_html(homepage_r.text))
        all_phones.update(extract_phones_from_html(homepage_r.text))
        all_addresses.update(extract_addresses_from_html(homepage_r.text))

        site_soc = extract_social_links_from_html(homepage_r.text, base)
        for p, links in site_soc.items():
            all_social[p].update(links)

        # Dynamic contact links
        dynamic_contacts = find_contact_links(homepage_r.text, base)
        for d_url in dynamic_contacts:
            fetch_and_extract(d_url)
    else:
        error_msg = "Connection failed or non-HTML response"

    # 2. Scrape Known Contact Paths
    for path in CONTACT_PATHS:
        fetch_and_extract(base + path)

    # Format output
    social_formatted = {p: ", ".join(sorted(links)) for p, links in all_social.items()}

    # Clean and limit addresses to top 3 concise physical addresses (longest first)
    clean_addrs = sorted(all_addresses, key=len, reverse=True)[:3]

    elapsed_sec = round(time.time() - start_time, 2)
    has_data = bool(all_emails or all_phones or clean_addrs or any(all_social.values()))

    status = "completed" if has_data else ("failed" if error_msg else "no_data")

    return {
        "db_id": db_id,
        "website": website,
        "domain": domain,
        "timestamp": scraped_timestamp,
        "time_taken_sec": elapsed_sec,
        "domain_created_at": whois_info.get("domain_created_at"),
        "domain_expires_at": whois_info.get("domain_expires_at"),
        "domain_age_years": whois_info.get("domain_age_years"),
        "homepage_markdown": homepage_markdown,
        "emails": sorted(all_emails),
        "phones": sorted(all_phones),
        "addresses": clean_addrs,
        "social_links": social_formatted,
        "pages_crawled": len(crawled),
        "status": status,
        "error_message": error_msg,
    }
