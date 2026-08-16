import re
import json
from bs4 import BeautifulSoup

DUMMY_PHONE_NUMBERS = {
    "2597462153", "26921562148", "310259121563", "1234567890",
    "0000000000", "9999999999", "1111111111", "1234567"
}


def clean_phone_number(p: str) -> str | None:
    """Validate and format a phone number with country code."""
    if not p:
        return None
    p = p.strip()
    # Strip leading label prefixes
    p = re.sub(r"^(tel:|phone:|call:|call us:)", "", p, flags=re.I).strip()
    digits = re.sub(r"[^\d+]", "", p)

    if digits.startswith("00"):
        digits = "+" + digits[2:]

    # Handle Indian landlines with leading 0 (e.g. 04035610885 -> +914035610885)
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

    # Reject known dummy / placeholder template numbers
    if any(d in pure for d in DUMMY_PHONE_NUMBERS):
        return None

    # Length requirement: phone digits must be between 7 and 15 digits
    if 7 <= len(pure) <= 15:
        # Exclude date patterns like 20260807
        if not re.match(r"^(19|20)\d{2}(0[1-9]|1[0-2])", pure):
            if len(pure) == 11 and pure.startswith("1"):
                return f"+1 ({pure[1:4]}) {pure[4:7]}-{pure[7:]}"
            elif len(pure) == 12 and pure.startswith("91"):
                return f"+91 {pure[2:7]} {pure[7:]}"
            return digits

    return None


def extract_phones_from_html(html: str) -> set[str]:
    """Extract strictly verified phone numbers from HTML pages."""
    phones = set()
    soup = BeautifulSoup(html, "lxml")

    # 1. Parse tel: links (most reliable source!)
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith("tel:"):
            c = clean_phone_number(href.replace("tel:", "").split("?")[0])
            if c:
                phones.add(c)

    # 2. Parse Schema.org JSON-LD telephone attributes
    for tag in soup.find_all("script", type="application/ld+json"):
        if not tag.string:
            continue
        try:
            data = json.loads(tag.string)
            def find_phones(obj):
                if isinstance(obj, dict):
                    for k, v in obj.items():
                        if k in ("telephone", "phone", "fax") and isinstance(v, str):
                            c = clean_phone_number(v)
                            if c:
                                phones.add(c)
                        else:
                            find_phones(v)
                elif isinstance(obj, list):
                    for item in obj:
                        find_phones(item)
            find_phones(data)
        except Exception:
            pass

    # 3. HTML containers matching explicit phone/contact labels
    for tag in soup.find_all(["div", "p", "span", "address", "li", "td", "h4", "h5"]):
        cls_id = (tag.get("class", []) if isinstance(tag.get("class"), list) else []) + [tag.get("id", "")]
        cls_str = " ".join(str(x) for x in cls_id).lower()
        txt = tag.get_text(" ", strip=True)

        if any(k in cls_str for k in ["info", "call", "header", "footer", "contact", "phone", "media", "top"]):
            # Only match if phone label or pattern is present
            if any(l in txt.lower() for l in ["call", "ph:", "phone", "tel:", "contact"]):
                for match in re.findall(r"(?:\+?\d{1,4}[-.\s]?)?\(?\d{2,5}\)?[-.\s]?\d{3,4}[-.\s]?\d{3,4}\b", txt):
                    c = clean_phone_number(match)
                    if c:
                        phones.add(c)

    return phones


def extract_phones_from_js(js_text: str) -> set[str]:
    """Extract phones ONLY from explicit JSON keys in JS code (preventing random math/array numbers)."""
    phones = set()
    phone_matches = re.findall(r'(?:phone|telephone|mobile)\s*:\s*"([^"]{5,30})"', js_text, re.I)
    for ph in phone_matches:
        c = clean_phone_number(ph)
        if c:
            phones.add(c)
    return phones
