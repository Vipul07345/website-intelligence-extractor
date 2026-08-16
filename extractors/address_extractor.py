import re
import json
from bs4 import BeautifulSoup

ADDRESS_KEYWORDS = [
    "complex", "building", "street", "st", "avenue", "ave", "road", "rd",
    "nagar", "dilsukhnagar", "hyderabad", "telangana", "500060", "suite", "ste",
    "floor", "po box", "zip", "postal", "vancouver", "toronto", "london",
    "new york", "bengaluru", "mumbai", "delhi", "chennai", "kolkata", "pune",
    "ahmedabad", "gurgaon", "noida", "sector", "colony", "marg", "chowk",
    "kamala", "croma", "gajam", "india", "usa", "uk", "canada", "san francisco"
]

IGNORE_ADDRESS_PATTERNS = [
    "street-address", "addresslocality", "addressregion", "postalcode", "addresscountry",
    "hours", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    "dancing street", "huyi", "lorem", "ipsum", "select subject", "submit message",
    "hiring", "support engineer", "leave a message", "ready to help", "explore what we offer",
    "what industries", "can shellx", "helps the clients", "recaptiualize", "metrics",
    "content", "communities", "web-enabled", "strategy", "experience", "blog list", "home blog",
    "categories", "navigation", "menu", "search here", "read more", "solutions engineering",
    "see all solutions", "customer service", "slack connect", "hosting resources", "newsroom",
    "careers investors", "works where your team"
]


def extract_addresses_from_html(html: str) -> set[str]:
    """Extract physical street addresses strictly from HTML pages."""
    addresses = set()
    soup = BeautifulSoup(html, "lxml")

    # 1. JSON-LD Schema.org PostalAddress
    for tag in soup.find_all("script", type="application/ld+json"):
        if not tag.string:
            continue
        try:
            data = json.loads(tag.string)
            def find_address(obj):
                if isinstance(obj, dict):
                    if obj.get("@type") in ("PostalAddress", "Place") or "addressLocality" in obj or "streetAddress" in obj:
                        parts = [obj.get("streetAddress"), obj.get("addressLocality"), obj.get("addressRegion"), obj.get("postalCode"), obj.get("addressCountry")]
                        clean_parts = [str(p).strip() for p in parts if p]
                        if clean_parts:
                            addresses.add(", ".join(clean_parts))
                    for k, v in obj.items():
                        if k in ("address", "location") and isinstance(v, str):
                            addresses.add(v.strip())
                        else:
                            find_address(v)
                elif isinstance(obj, list):
                    for item in obj:
                        find_address(item)
            find_address(data)
        except Exception:
            pass

    # 2. HTML address containers
    for tag in soup.find_all(["address", "div", "p", "span", "li"]):
        cls_id = (tag.get("class", []) if isinstance(tag.get("class"), list) else []) + [tag.get("id", "")]
        cls_str = " ".join(str(x) for x in cls_id).lower()
        txt = tag.get_text(" ", strip=True)

        if any(k in cls_str for k in ["address", "location", "footer", "header", "office", "headquarters"]):
            clean_txt = re.sub(r"^(our office address|office address|our location|location|address)\s*:?\s*", "", txt, flags=re.I).strip()
            if any(kw in clean_txt.lower() for kw in ADDRESS_KEYWORDS):
                if 15 <= len(clean_txt) <= 250 and not any(ign in clean_txt.lower() for ign in ["privacy", "terms", "cookie", "copyright", "all rights", "subscribe", "newsletter", "working hours", "weekdays"]):
                    addresses.add(clean_txt)

    # Clean and filter out non-address text
    clean_addresses = set()
    seen_normalized = set()
    for addr in addresses:
        addr = addr.strip()
        addr = re.sub(r"^(our office address|office address|our location|location|address)\s*:?\s*", "", addr, flags=re.I).strip()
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

    return clean_addresses


def extract_addresses_from_js(js_text: str) -> set[str]:
    """Extract location strings from JavaScript bundle objects."""
    addresses = set()
    loc_matches = re.findall(r'(?:location|address)\s*:\s*"([^"]{3,120})"', js_text, re.I)
    for loc in loc_matches:
        if not any(ign in loc.lower() for ign in ["http", "pop", "react", "window", "null", "undefined", "function", ".png", ".jpg", ".svg", ".css", ".js"]):
            addresses.add(loc.strip())
    return addresses
