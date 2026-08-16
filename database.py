import sqlite3
import threading
import logging
from typing import Optional, List, Dict, Tuple
from config import DB_PATH

log = logging.getLogger(__name__)
_db_lock = threading.Lock()


def get_db_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    return conn


def init_db():
    """Initialize SQLite tables and indexes."""
    with _db_lock:
        conn = get_db_connection()
        cursor = conn.cursor()

        # Queue / Websites table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS websites (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url TEXT UNIQUE NOT NULL,
                domain TEXT NOT NULL,
                status TEXT DEFAULT 'pending',
                error_message TEXT,
                pages_crawled INTEGER DEFAULT 0,
                time_taken_sec REAL DEFAULT 0.0,
                domain_created_at TEXT,
                domain_expires_at TEXT,
                domain_age_years TEXT,
                homepage_markdown TEXT,
                scraped_at TIMESTAMP
            );
        """)

        # Extracted Results table (EXACTLY 1 UNIQUE ROW PER WEBSITE)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS extracted_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                website_id INTEGER UNIQUE NOT NULL,
                url TEXT NOT NULL,
                status TEXT DEFAULT 'completed',
                email TEXT,
                phone TEXT,
                address TEXT,
                domain_created_at TEXT,
                domain_expires_at TEXT,
                domain_age_years TEXT,
                homepage_markdown TEXT,
                linkedin TEXT,
                facebook TEXT,
                instagram TEXT,
                twitter TEXT,
                youtube TEXT,
                github TEXT,
                tiktok TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (website_id) REFERENCES websites(id) ON DELETE CASCADE
            );
        """)

        # Migration: Add new columns if table already exists
        for col in ["domain_created_at", "domain_expires_at", "domain_age_years", "homepage_markdown"]:
            try:
                cursor.execute(f"ALTER TABLE websites ADD COLUMN {col} TEXT;")
            except Exception:
                pass
            try:
                cursor.execute(f"ALTER TABLE extracted_results ADD COLUMN {col} TEXT;")
            except Exception:
                pass

        try:
            cursor.execute("ALTER TABLE extracted_results ADD COLUMN status TEXT DEFAULT 'completed';")
        except Exception:
            pass

        # Indexes
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_websites_status ON websites(status);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_websites_url ON websites(url);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_results_website ON extracted_results(website_id);")

        conn.commit()
        conn.close()
        log.info(f"Database initialized at {DB_PATH}")


def reset_interrupted_tasks():
    """Reset any tasks left in 'processing' status back to 'pending' for seamless resume."""
    with _db_lock:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("UPDATE websites SET status = 'pending' WHERE status = 'processing'")
        conn.commit()
        conn.close()


def load_urls_into_queue(urls: List[str]) -> int:
    """Insert URLs into websites and extracted_results queue with status = 'pending'."""
    added = 0
    with _db_lock:
        conn = get_db_connection()
        cursor = conn.cursor()
        for url in urls:
            url = url.strip()
            if not url:
                continue
            if not url.startswith("http"):
                url = "https://" + url

            from urllib.parse import urlparse
            domain = urlparse(url).netloc.lower()

            # 1. Websites queue table
            cursor.execute(
                """
                INSERT INTO websites (url, domain, status, error_message, pages_crawled, time_taken_sec)
                VALUES (?, ?, 'pending', NULL, 0, 0.0)
                ON CONFLICT(url) DO UPDATE SET
                    status = 'pending',
                    error_message = NULL,
                    pages_crawled = 0,
                    time_taken_sec = 0.0
                """,
                (url, domain)
            )

            # Fetch website_id
            cursor.execute("SELECT id FROM websites WHERE url = ?", (url,))
            row = cursor.fetchone()
            if row:
                wid = row["id"]
                # 2. Extracted results table (visible as 'pending' in both DB tables!)
                cursor.execute(
                    """
                    INSERT INTO extracted_results (website_id, url, status, email, phone, address)
                    VALUES (?, ?, 'pending', '', '', '')
                    ON CONFLICT(website_id) DO UPDATE SET
                        status = 'pending'
                    """,
                    (wid, url)
                )

            added += 1

        conn.commit()
        conn.close()
    return added


def get_pending_batch(batch_size: int = 10) -> List[Dict]:
    """Fetch next batch of pending websites and atomically set status to 'processing'."""
    batch = []
    with _db_lock:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute(
            "SELECT id, url, domain FROM websites WHERE status = 'pending' LIMIT ?",
            (batch_size,)
        )
        rows = cursor.fetchall()

        if rows:
            ids = [row["id"] for row in rows]
            placeholders = ",".join("?" * len(ids))
            cursor.execute(
                f"UPDATE websites SET status = 'processing' WHERE id IN ({placeholders})",
                ids
            )
            conn.commit()

            for row in rows:
                batch.append({"id": row["id"], "url": row["url"], "domain": row["domain"]})

        conn.close()
    return batch


def save_scraping_result(result: Dict):
    """Save scraping output to SQLite database (EXACTLY 1 ROW PER WEBSITE)."""
    with _db_lock:
        conn = get_db_connection()
        cursor = conn.cursor()

        website_id = result.get("db_id")
        url = result["website"]
        status = result.get("status", "completed")
        error_msg = result.get("error_message")
        pages_crawled = result.get("pages_crawled", 0)
        time_taken = result.get("time_taken_sec", 0.0)
        scraped_at = result.get("timestamp")
        domain_created = result.get("domain_created_at")
        domain_expires = result.get("domain_expires_at")
        domain_age = result.get("domain_age_years")
        hp_md = result.get("homepage_markdown", "")

        # 1. Update websites table status & WHOIS metadata
        if website_id:
            cursor.execute(
                """
                UPDATE websites
                SET status = ?, error_message = ?, pages_crawled = ?, time_taken_sec = ?,
                    domain_created_at = ?, domain_expires_at = ?, domain_age_years = ?, homepage_markdown = ?, scraped_at = ?
                WHERE id = ?
                """,
                (status, error_msg, pages_crawled, time_taken, domain_created, domain_expires, domain_age, hp_md, scraped_at, website_id)
            )
        else:
            cursor.execute(
                """
                INSERT OR REPLACE INTO websites (url, domain, status, error_message, pages_crawled, time_taken_sec, domain_created_at, domain_expires_at, domain_age_years, homepage_markdown, scraped_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (url, result.get("domain", ""), status, error_msg, pages_crawled, time_taken, domain_created, domain_expires, domain_age, hp_md, scraped_at)
            )
            website_id = cursor.lastrowid

        # 2. Insert OR REPLACE into extracted_results table (1 SINGLE ROW PER WEBSITE)
        email_str = ", ".join(result.get("emails", []))
        phone_str = ", ".join(result.get("phones", []))
        addr_str = " | ".join(result.get("addresses", []))
        soc = result.get("social_links", {})

        cursor.execute(
            """
            INSERT OR REPLACE INTO extracted_results
            (website_id, url, status, email, phone, address, domain_created_at, domain_expires_at, domain_age_years, homepage_markdown, linkedin, facebook, instagram, twitter, youtube, github, tiktok)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                website_id, url, status, email_str, phone_str, addr_str,
                domain_created, domain_expires, domain_age, hp_md,
                soc.get("linkedin", ""), soc.get("facebook", ""),
                soc.get("instagram", ""), soc.get("twitter", ""),
                soc.get("youtube", ""), soc.get("github", ""),
                soc.get("tiktok", "")
            )
        )

        conn.commit()
        conn.close()


def get_queue_stats() -> Dict[str, int]:
    """Get current count of pending, completed, failed, and total websites."""
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT status, COUNT(*) as cnt FROM websites GROUP BY status")
    rows = cursor.fetchall()
    stats = {"pending": 0, "processing": 0, "completed": 0, "failed": 0, "no_data": 0, "total": 0}
    for row in rows:
        st = row["status"]
        if st in stats:
            stats[st] = row["cnt"]
        stats["total"] += row["cnt"]

    conn.close()
    return stats
