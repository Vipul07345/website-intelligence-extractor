import re
from bs4 import BeautifulSoup

EMAIL_REGEX = re.compile(
    r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"
)

OBFUSCATED_EMAIL_REGEX = re.compile(
    r"\b[A-Za-z0-9._%+\-]+\s*(?:\[at\]|\(at\)|@)\s*[A-Za-z0-9.\-]+\s*(?:\[dot\]|\(dot\)|\.)\s*[A-Za-z]{2,}\b",
    re.IGNORECASE
)

HEX_KEY_REGEX = re.compile(r"^[0-9a-f]{20,64}$", re.I)

INVALID_PREFIXES = ("u002f", "\\u002f", "0x", "%2f", "http", "www", "image", "asset", "icon", "logo", "npm")

INVALID_DOMAIN_SUFFIXES = (
    "sentry.io", "ingest.sentry.io", "bugsnag.com", "rollbar.com", "logrocket.com",
    "segment.io", "segment.com", "mixpanel.com", "amplitude.com", "newrelic.com",
    "datadoghq.com", "wixpress.com", "squarespace.com", "example.com", "domain.com",
    "yourdomain.com", "test.com", "mattboldt.com", "jquery.com", "bootstrap.com",
    "fontawesome.com", "videojs.com", "rive.app", "teamwork.com", "schema.org",
    "w3.org", "github.com", "unpkg.com"
)


def decode_cloudflare_email(cf_hex: str) -> str:
    """Decode Cloudflare hex-encoded email protection string."""
    try:
        k = int(cf_hex[:2], 16)
        return "".join(chr(int(cf_hex[i:i+2], 16) ^ k) for i in range(2, len(cf_hex), 2))
    except Exception:
        return ""


IMAGE_EXTENSIONS = ("png", "jpg", "jpeg", "webp", "gif", "svg", "webm", "mp4", "avi", "mov", "css", "js", "ts")


def is_valid_email(email: str) -> bool:
    """Strict validation to filter out Sentry keys, JS hex hashes, retina images (@2x.jpg), and analytics domains."""
    if not email or "@" not in email:
        return False

    email = email.lower().strip(".")
    username, domain = email.rsplit("@", 1)

    # Reject retina image filenames like `@2x.jpg`, `@3x.png`, `@2x.webm`
    if re.match(r"^[1-4]x\.(png|jpg|jpeg|webp|gif|svg|webm)$", domain, re.I):
        return False

    # Reject domain ending with image/media extension
    ext = domain.split(".")[-1]
    if ext in IMAGE_EXTENSIONS:
        return False

    # Strip unicode slash escapes
    if username.startswith("u002f") or username.startswith("\\u002f"):
        username = username.replace("u002f", "").replace("\\u002f", "")

    # Reject hex hash usernames (e.g. Sentry DSN key 3e6b0deb414549c8901b5382885e478b)
    if HEX_KEY_REGEX.match(username):
        return False

    # Reject invalid prefixes
    if any(username.startswith(prefix) for prefix in INVALID_PREFIXES):
        return False

    # Reject Sentry, analytics, and open-source library domains
    if any(domain == d or domain.endswith("." + d) for d in INVALID_DOMAIN_SUFFIXES):
        return False

    # Valid domain structure check
    if "." not in domain or len(domain.split(".")[-1]) < 2:
        return False

    if len(username) < 2 or len(username) > 64:
        return False

    return True


def extract_emails_from_text(text: str) -> set[str]:
    """Extract standard and de-obfuscated emails from raw text string."""
    found = EMAIL_REGEX.findall(text)
    clean = set()
    for e in found:
        e = e.lower().strip(".")
        if is_valid_email(e):
            clean.add(e)

    # De-obfuscate [at] / (at) / [dot]
    obfuscated = OBFUSCATED_EMAIL_REGEX.findall(text)
    for e in obfuscated:
        de_obs = e.lower().replace(" ", "").replace("[at]", "@").replace("(at)", "@").replace("[dot]", ".").replace("(dot)", ".")
        if is_valid_email(de_obs):
            clean.add(de_obs)

    return clean


def extract_emails_from_html(html: str) -> set[str]:
    """Extract emails from HTML text, mailto: links, and Cloudflare protection attributes."""
    emails = extract_emails_from_text(html)
    soup = BeautifulSoup(html, "lxml")

    # 1. Parse mailto: links
    for tag in soup.find_all("a", href=True):
        href = tag["href"]
        if href.startswith("mailto:"):
            addr = href.replace("mailto:", "").split("?")[0].strip().lower()
            if is_valid_email(addr):
                emails.add(addr)

    # 2. Parse Cloudflare email protection data attributes
    for tag in soup.find_all(attrs={"data-cfemail": True}):
        decoded = decode_cloudflare_email(tag["data-cfemail"])
        if is_valid_email(decoded):
            emails.add(decoded.lower())

    # 3. Parse Cloudflare email protection href links
    for tag in soup.find_all("a", href=True):
        if "/cdn-cgi/l/email-protection#" in tag["href"]:
            cf_hex = tag["href"].split("#")[-1]
            decoded = decode_cloudflare_email(cf_hex)
            if is_valid_email(decoded):
                emails.add(decoded.lower())

    return emails
