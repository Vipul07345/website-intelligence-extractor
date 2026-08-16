import logging
from datetime import datetime
from typing import Dict, Optional
import whois

log = logging.getLogger("WhoisExtractor")


def get_domain_whois_info(domain: str) -> Dict[str, Optional[str]]:
    """Fetch WHOIS registration details for a domain name."""
    result = {
        "domain_created_at": None,
        "domain_expires_at": None,
        "domain_age_years": None,
    }

    if not domain:
        return result

    # Clean domain (strip www., http, ports)
    clean_domain = domain.lower().replace("http://", "").replace("https://", "").split("/")[0].split(":")[0]
    if clean_domain.startswith("www."):
        clean_domain = clean_domain[4:]

    try:
        w = whois.whois(clean_domain)

        c_date = w.creation_date
        e_date = w.expiration_date

        if isinstance(c_date, list) and c_date:
            c_date = c_date[0]
        if isinstance(e_date, list) and e_date:
            e_date = e_date[0]

        # Timezone offset handling
        if c_date and hasattr(c_date, "tzinfo") and c_date.tzinfo is not None:
            c_date = c_date.replace(tzinfo=None)
        if e_date and hasattr(e_date, "tzinfo") and e_date.tzinfo is not None:
            e_date = e_date.replace(tzinfo=None)

        if isinstance(c_date, datetime):
            result["domain_created_at"] = c_date.strftime("%Y-%m-%d")

            today = datetime.now()
            age_days = (today - c_date).days
            age_years = round(age_days / 365.25, 1)
            result["domain_age_years"] = f"{age_years} years ({age_days} days)"

        if isinstance(e_date, datetime):
            result["domain_expires_at"] = e_date.strftime("%Y-%m-%d")

    except Exception as e:
        log.debug(f"WHOIS lookup failed for {clean_domain}: {e}")

    return result
