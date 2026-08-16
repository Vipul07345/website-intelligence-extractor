import csv
import json
import logging
from config import DEFAULT_OUTPUT_CSV, DEFAULT_FLAT_CSV
from database import get_db_connection

log = logging.getLogger(__name__)


def export_to_csv(output_csv: str = DEFAULT_OUTPUT_CSV, flat_csv: str = DEFAULT_FLAT_CSV) -> tuple[int, int]:
    """
    Export extracted results from SQLite database to emails.csv and emails_flat.csv.
    Returns tuple: (total_rows_exported, total_unique_emails)
    """
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT w.url as website, w.scraped_at as timestamp, w.time_taken_sec, w.pages_crawled, w.status,
               w.domain_created_at, w.domain_expires_at, w.domain_age_years, w.homepage_markdown,
               r.email, r.phone, r.address, r.linkedin, r.facebook, r.instagram, r.twitter, r.youtube, r.github, r.tiktok
        FROM websites w
        LEFT JOIN extracted_results r ON w.id = r.website_id
        ORDER BY w.id ASC
    """)
    rows = cursor.fetchall()
    conn.close()

    headers = [
        "timestamp", "website", "email", "phone", "address",
        "domain_created_at", "domain_expires_at", "domain_age_years", "homepage_markdown",
        "linkedin", "facebook", "instagram", "twitter", "youtube", "github", "tiktok",
        "pages_crawled", "time_taken_sec", "status"
    ]

    total_rows = 0
    unique_emails = set()

    with open(output_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        for r in rows:
            ts = r["timestamp"] or ""
            web = r["website"] or ""
            em = r["email"] or ""
            ph = r["phone"] or ""
            addr = r["address"] or ""
            c_date = r["domain_created_at"] or ""
            e_date = r["domain_expires_at"] or ""
            d_age = r["domain_age_years"] or ""
            hp_md = r["homepage_markdown"] or ""
            li = r["linkedin"] or ""
            fb = r["facebook"] or ""
            ig = r["instagram"] or ""
            tw = r["twitter"] or ""
            yt = r["youtube"] or ""
            gh = r["github"] or ""
            tt = r["tiktok"] or ""
            pc = r["pages_crawled"] or 0
            tt_sec = r["time_taken_sec"] or 0.0
            st = r["status"] or ""

            writer.writerow([ts, web, em, ph, addr, c_date, e_date, d_age, hp_md, li, fb, ig, tw, yt, gh, tt, pc, tt_sec, st])
            total_rows += 1
            if em:
                unique_emails.add(em)

    # Save flat list of unique emails
    with open(flat_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["email"])
        for e in sorted(unique_emails):
            writer.writerow([e])

    log.info(f"Exported {total_rows} rows to {output_csv}")
    log.info(f"Exported {len(unique_emails)} unique emails to {flat_csv}")
    return total_rows, len(unique_emails)


def export_to_json(output_json: str = "data/results.json") -> int:
    """Export DB data to clean JSON format."""
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT w.id, w.url as website, w.domain, w.status, w.scraped_at, w.time_taken_sec, w.pages_crawled,
               r.email, r.phone, r.address, r.linkedin, r.facebook, r.instagram, r.twitter, r.youtube, r.github, r.tiktok
        FROM websites w
        LEFT JOIN extracted_results r ON w.id = r.website_id
        ORDER BY w.id ASC
    """)
    rows = cursor.fetchall()
    conn.close()

    site_map = {}
    for r in rows:
        wid = r["id"]
        if wid not in site_map:
            site_map[wid] = {
                "website": r["website"],
                "domain": r["domain"],
                "status": r["status"],
                "timestamp": r["scraped_at"],
                "time_taken_sec": r["time_taken_sec"],
                "pages_crawled": r["pages_crawled"],
                "emails": [],
                "phone": r["phone"],
                "address": r["address"],
                "social_links": {
                    "linkedin": r["linkedin"], "facebook": r["facebook"],
                    "instagram": r["instagram"], "twitter": r["twitter"],
                    "youtube": r["youtube"], "github": r["github"], "tiktok": r["tiktok"]
                }
            }
        if r["email"]:
            site_map[wid]["emails"].append(r["email"])

    data = list(site_map.values())
    with open(output_json, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

    return len(data)
