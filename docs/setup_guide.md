# 🚀 Website Intelligence Extractor - Setup & Usage Guide

This guide explains how to install, configure, and execute the **Website Intelligence Extractor** tool.

---

## 📂 Project Directory Structure

```
website-intelligence-extractor/
├── input/
│   └── urls.csv          <-- Target URLs placed here
├── output/
│   ├── emails.csv        <-- CSV export generated here
│   └── emails_flat.csv   <-- Flat list of unique emails
├── data/
│   └── scraper.db        <-- Resumable SQLite Database
├── extractors/
│   ├── email_extractor.py   <-- Email parser
│   ├── phone_extractor.py   <-- Phone parser with country codes
│   ├── address_extractor.py <-- Street address parser
│   ├── social_extractor.py  <-- Social media parser
│   ├── whois_extractor.py   <-- WHOIS metadata parser
│   └── markdown_extractor.py<-- Homepage Markdown converter
├── config.py             <-- Configuration settings & timeouts
├── database.py           <-- SQLite queue & state manager
├── scraper.py            <-- Multi-threaded domain crawler
├── exporter.py           <-- CSV & JSON exporter
└── run.py                <-- Main CLI execution script
```

---

## ⚙️ Installation & Setup

1. Open terminal/cmd in the repository directory.
2. Install required Python dependencies:
   ```bash
   pip install -r requirements.txt
   ```

---

## 🎯 Preparing Input URLs

Create or update `input/urls.csv` and list the website URLs to scrape (one per line):

```csv
website
https://apple.com
https://microsoft.com
https://google.com
https://openai.com
```

---

## 🚀 Running the Scraper

Run the batch processor:

```bash
python run.py --threads 12
```

- **For maximum concurrency (20 parallel worker threads):**
  ```bash
  python run.py --threads 20 --batch-size 30 --export
  ```

---

## 📊 Exporting Results to CSV

Results are stored automatically in SQLite database (`data/scraper.db`) and exported to `output/emails.csv`.

To export the database to CSV at any time without re-scraping:

```bash
python run.py --export-only
```

---

## 💡 Key Features & Validation

1. **Phone Number Verification**:
   - Parses `<a href="tel:...">` links.
   - Parses Schema.org JSON-LD `telephone` microdata.
   - Formats numbers with international country codes (`+1`, `+91`, `+44`).

2. **Resumable Queue**:
   - Progress is saved atomically in `data/scraper.db`. If interrupted, re-running `python run.py` automatically resumes from where it left off.
