import re
from urllib.parse import urljoin, urlparse

SOCIAL_PATTERNS = {
    "linkedin":  re.compile(r"https?://(?:www\.)?linkedin\.com/(?:company|in|pub)/[A-Za-z0-9_\-\.%]+", re.I),
    "facebook":  re.compile(r"https?://(?:www\.)?facebook\.com/(?:pages/)?(?:[A-Za-z0-9_\-\.]+/)?(?:profile\.php\?id=\d+|[A-Za-z0-9_\-\.]+)", re.I),
    "instagram": re.compile(r"https?://(?:www\.)?instagram\.com/[A-Za-z0-9_\-\.]+", re.I),
    "twitter":   re.compile(r"https?://(?:www\.)?(?:twitter\.com|x\.com)/[A-Za-z0-9_]+", re.I),
    "youtube":   re.compile(r"https?://(?:www\.)?youtube\.com/(?:user/|channel/|c/|@)?[A-Za-z0-9_\-\.]+", re.I),
    "github":    re.compile(r"https?://(?:www\.)?github\.com/[A-Za-z0-9_\-\.]+", re.I),
    "tiktok":    re.compile(r"https?://(?:www\.)?tiktok\.com/@[A-Za-z0-9_\-\.]+", re.I),
}

IGNORE_SOCIAL = {
    "facebook.com/sharer", "facebook.com/share", "twitter.com/intent", "twitter.com/share",
    "x.com/intent", "x.com/share", "linkedin.com/share", "linkedin.com/sharing",
    "instagram.com/p/", "github.com/features", "github.com/pricing"
}


def clean_social_url(url: str) -> str:
    url = url.rstrip("/").split("?")[0]
    return url


def extract_social_links_from_text(text: str) -> dict[str, set[str]]:
    found = {platform: set() for platform in SOCIAL_PATTERNS}
    for platform, pattern in SOCIAL_PATTERNS.items():
        for match in pattern.findall(text):
            cleaned = clean_social_url(match)
            if not any(ign in cleaned.lower() for ign in IGNORE_SOCIAL):
                found[platform].add(cleaned)
    return found


def extract_social_links_from_html(html: str, base_url: str) -> dict[str, set[str]]:
    from bs4 import BeautifulSoup
    found = extract_social_links_from_text(html)
    soup = BeautifulSoup(html, "lxml")
    for a in soup.find_all("a", href=True):
        full = urljoin(base_url, a["href"])
        for platform, pattern in SOCIAL_PATTERNS.items():
            if pattern.search(full):
                cleaned = clean_social_url(full)
                if not any(ign in cleaned.lower() for ign in IGNORE_SOCIAL):
                    found[platform].add(cleaned)
    return found
