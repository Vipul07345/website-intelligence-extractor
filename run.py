import os
import sys
import time
import logging
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from tqdm import tqdm

from config import DEFAULT_INPUT_CSV, DEFAULT_OUTPUT_CSV, DEFAULT_FLAT_CSV, DEFAULT_THREADS, DEFAULT_DEPTH
from database import init_db, load_urls_into_queue, get_pending_batch, save_scraping_result, get_queue_stats
from scraper import scrape_website
from exporter import export_to_csv

# Setup clean console logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("ScraperRunner")


def read_and_consume_urls_from_file(file_path: str) -> list[str]:
    """Read website URLs from CSV file, load into list, and clear file (reset header) after ingestion."""
    urls = []
    if not os.path.exists(file_path):
        return urls

    try:
        with open(file_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.lower().startswith("website") or line.lower().startswith("url"):
                    continue
                parts = [p.strip() for p in line.split(",") if p.strip()]
                for part in parts:
                    if "." in part or part.startswith("http"):
                        urls.append(part)
                        break

        # Clear input file after reading so new URLs can be dropped in anytime
        if urls:
            with open(file_path, "w", encoding="utf-8") as f:
                f.write("website\n")
            log.info(f"Ingested {len(urls)} URLs into SQLite DB queue and cleared '{file_path}'.")
    except Exception as e:
        log.error(f"Failed to read/clear input file {file_path}: {e}")
    return urls


def run_batch_processor(threads: int = DEFAULT_THREADS, depth: int = DEFAULT_DEPTH, batch_size: int = 20):
    """Run continuous batch processor pool pulling pending items from SQLite queue."""
    log.info(f"Starting continuous batch processor with {threads} worker threads...")

    stats = get_queue_stats()
    total_pending = stats["pending"]
    if total_pending == 0:
        log.info("No pending websites in queue to process.")
        return

    pbar = tqdm(total=total_pending, desc="Scraping Queue", unit="site")
    pool = ThreadPoolExecutor(max_workers=threads)

    try:
        active_futures = {}
        while True:
            # Dynamically top up worker pool queue
            slots = (threads * 2) - len(active_futures)
            if slots > 0:
                batch = get_pending_batch(batch_size=slots)
                for item in batch:
                    f = pool.submit(scrape_website, item, depth)
                    active_futures[f] = item

            if not active_futures:
                break

            # Process finished tasks as soon as they complete
            done_futures = [f for f in list(active_futures.keys()) if f.done()]
            if not done_futures:
                time.sleep(0.1)
                continue

            for future in done_futures:
                item = active_futures.pop(future)
                try:
                    result = future.result()
                    save_scraping_result(result)

                    site = result["website"]
                    em_cnt = len(result["emails"])
                    ph_cnt = len(result["phones"])
                    addr_cnt = len(result["addresses"])
                    dur = result["time_taken_sec"]
                    status = result["status"]

                    if status == "completed":
                        log.info(f"✓ {site} → {em_cnt} email(s), {ph_cnt} phone(s), {addr_cnt} address(es) [{dur}s]")
                    elif status == "no_data":
                        log.info(f"⚪ {site} → no contact info [{dur}s]")
                    else:
                        log.warning(f"✗ {site} → failed: {result.get('error_message')} [{dur}s]")

                except Exception as e:
                    log.error(f"Exception processing {item['url']}: {e}")
                    save_scraping_result({
                        "db_id": item["id"],
                        "website": item["url"],
                        "domain": item["domain"],
                        "status": "failed",
                        "error_message": str(e),
                        "time_taken_sec": 0.0,
                        "emails": [],
                        "phones": [],
                        "addresses": [],
                        "social_links": {},
                        "pages_crawled": 0
                    })

                pbar.update(1)

        pool.shutdown(wait=True)

    except KeyboardInterrupt:
        log.warning("\n[CTRL+C] Interrupted by user! All progress saved in SQLite database.")
        try:
            pool.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
        pbar.close()
        sys.exit(0)
    finally:
        try:
            pbar.close()
        except Exception:
            pass

    # Final stats report
    final_stats = get_queue_stats()
    log.info("─" * 50)
    log.info(f"Queue Status: Total={final_stats['total']} | Completed={final_stats['completed']} | No Data={final_stats['no_data']} | Failed={final_stats['failed']} | Pending={final_stats['pending']}")


def main():
    parser = argparse.ArgumentParser(description="Production SQLite Bulk Email & Contact Scraper Engine")
    parser.add_argument("--input", default=DEFAULT_INPUT_CSV, help="Input CSV/TXT file with website URLs")
    parser.add_argument("--output", default=DEFAULT_OUTPUT_CSV, help="Output CSV file path")
    parser.add_argument("--flat", default=DEFAULT_FLAT_CSV, help="Output flat email list CSV file path")
    parser.add_argument("--threads", type=int, default=DEFAULT_THREADS, help="Number of concurrent scraper threads")
    parser.add_argument("--depth", type=int, default=DEFAULT_DEPTH, help="Crawl depth per website (default: 2)")
    parser.add_argument("--batch-size", type=int, default=20, help="DB batch size per thread pool loop")
    parser.add_argument("--export", action="store_true", help="Export SQLite database to CSV after scraping")
    parser.add_argument("--export-only", action="store_true", help="Export existing SQLite database to CSV without scraping")
    args = parser.parse_args()

    # 1. Initialize SQLite Database & reset interrupted tasks
    init_db()
    from database import reset_interrupted_tasks
    reset_interrupted_tasks()

    if args.export_only:
        export_to_csv(args.output, args.flat)
        return

    # 2. Ingest URLs into SQLite Queue & clear input file
    urls = read_and_consume_urls_from_file(args.input)
    if urls:
        added = load_urls_into_queue(urls)
        log.info(f"Ingested {added} new URLs into SQLite database queue.")

    # 3. Process Batch Queue (saves results into SQLite DB)
    run_batch_processor(threads=args.threads, depth=args.depth, batch_size=args.batch_size)

    # 4. Optional CSV export
    if args.export:
        export_to_csv(args.output, args.flat)


if __name__ == "__main__":
    main()
