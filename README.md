# 🌐 Website Intelligence Extractor

> Automated website intelligence tool that extracts contact information, social profiles, domain metadata, and website content from public websites.

---

## 📋 Table of Contents
- [Overview](#-overview)
- [Features](#-features)
- [Architecture](#-architecture)
- [Extraction Pipeline](#-extraction-pipeline)
- [Supported Data Fields](#-supported-data-fields)
- [Tech Stack](#-tech-stack)
- [Installation](#-installation)
- [Configuration](#-configuration)
- [Usage Examples](#-usage-examples)
- [Example Input & Output](#-example-input--output)
- [Airtable Integration](#-airtable-integration)
- [n8n Webhook Integration](#-n8n-webhook-integration)
- [Project Structure](#-project-structure)
- [Security & Privacy](#-security--privacy)
- [Limitations & Responsible Crawling](#-limitations--responsible-crawling)
- [Future Improvements](#-future-improvements)
- [Author](#-author)

---

## 🔍 Overview

**Website Intelligence Extractor** is a production-ready python tool built for market research, lead enrichment, and digital intelligence gathering. It accepts website URLs, discovers internal contact paths and JavaScript bundles, and automatically extracts structured contact details, social profile links, domain WHOIS records, and clean homepage Markdown content.

Powered by a high-concurrency worker pool backed by a resumable SQLite database (WAL mode), the tool processes thousands of sites efficiently while maintaining deduplication and strict validation.

---

## ✨ Features

- 📧 **Advanced Email Scraping**: Parses standard text, `mailto:` links, obfuscated `user[at]domain[dot]com`, and decodes Cloudflare `data-cfemail` obfuscation. Filters out Sentry DSN keys, retina `@2x` assets, and vendor domains.
- 📞 **Strict Phone Verification**: Parses `<a href="tel:...">`, Schema.org JSON-LD, and contact headers. Formats phone numbers with international country codes (`+1`, `+91`, `+44`).
- 🏢 **Physical Street Address Extraction**: Extracts postal addresses from JSON-LD microdata and HTML containers.
- 🌐 **Social Profile Discovery**: Identifies verified links for LinkedIn, Facebook, Instagram, Twitter/X, YouTube, GitHub, and TikTok (ignoring share/intent dialogs).
- 📅 **Domain WHOIS Metadata**: Queries domain registries to calculate creation dates, expiry dates, and age in years.
- 📝 **Homepage Markdown Summary**: Converts homepage DOM tree into clean Markdown text for downstream LLM analysis.
- ⚡ **Multi-Threaded Queue**: High-throughput thread pool running against a resumable SQLite queue (`data/scraper.db`).
- 🔄 **Airtable & Webhook Sync**: Features an integrated Flask microservice (`webhook_server.py`) for n8n workflows and automated Airtable record writeback.

---

## 🏗️ Architecture

```
                  ┌───────────────────────────────┐
                  │          Website URL          │
                  └──────────────┬────────────────┘
                                 │
                                 ▼
                  ┌───────────────────────────────┐
                  │    Crawler / Page Discovery   │
                  └──────────────┬────────────────┘
                                 │
                                 ▼
                  ┌───────────────────────────────┐
                  │ Contact / About / Team        │
                  │ Sitemap / JS Script Bundles   │
                  └──────────────┬────────────────┘
                                 │
                                 ▼
                  ┌───────────────────────────────┐
                  │       Extraction Engine       │
                  └──────────────┬────────────────┘
                                 │
                                 ▼
                  ┌───────────────────────────────┐
                  │ Email + Phone + Address +     │
                  │ Social + Domain Metadata      │
                  └──────────────┬────────────────┘
                                 │
                                 ▼
                  ┌───────────────────────────────┐
                  │       Structured Results      │
                  └──────────────┬────────────────┘
                                 │
        ┌────────────────────────┼────────────────────────┐
        │                        │                        │
        ▼                        ▼                        ▼
┌──────────────┐         ┌──────────────┐         ┌──────────────┐
│  CSV Export  │         │   Airtable   │         │ n8n Webhook  │
└──────────────┘         └──────────────┘         └──────────────┘
```

---

## ⚙️ Extraction Pipeline

1. **Ingestion**: URLs are loaded from CSV or API payloads into the SQLite `websites` queue table with state `pending`.
2. **Page Crawling & Discovery**:
   - Fetches target domain using WAF bypass headers and rotated Desktop User-Agents.
   - Crawls known contact paths (`/contact`, `/about`, `/team`, `/leadership`, `/reach-us`).
   - Scans linked `.js` bundle files to extract contact info rendered dynamically in Single Page Applications (React/Vue/Angular).
3. **Information Extraction**:
   - Executes specialized modular extractors (`email_extractor`, `phone_extractor`, `address_extractor`, `social_extractor`, `whois_extractor`, `markdown_extractor`).
4. **Data Normalization & Deduplication**:
   - Cleans formatting, normalizes phone numbers, deduplicates email sets, and strips tracking parameters.
5. **Persistence & Export**:
   - Atomic write-back to SQLite tables (`websites` and `extracted_results`).
   - Export to `output/emails.csv`, `output/emails_flat.csv`, or real-time HTTP response.

---

## 📊 Supported Data Fields

| Field Name | Description | Example |
| :--- | :--- | :--- |
| `website` | Target website URL | `https://example.com` |
| `domain` | Extracted domain name | `example.com` |
| `emails` | Deduplicated contact email addresses | `contact@example.com` |
| `phones` | Verified phone numbers with country codes | `+1 (800) 555-0199` |
| `addresses` | Extracted physical street addresses | `100 Innovation Way, San Francisco, CA` |
| `linkedin` | LinkedIn company or profile URL | `https://linkedin.com/company/example` |
| `facebook` | Facebook page or profile URL | `https://facebook.com/example` |
| `instagram` | Instagram profile URL | `https://instagram.com/example` |
| `twitter` | Twitter / X profile URL | `https://twitter.com/example` |
| `youtube` | YouTube channel URL | `https://youtube.com/c/example` |
| `github` | GitHub organization/user URL | `https://github.com/example` |
| `tiktok` | TikTok profile URL | `https://tiktok.com/@example` |
| `domain_created_at` | Domain registration date | `1995-08-13` |
| `domain_expires_at` | Domain expiry date | `2027-08-13` |
| `domain_age_years` | Computed domain age | `31.0 years (11326 days)` |
| `homepage_markdown` | Cleaned homepage text in Markdown | `# Welcome to Example...` |
| `pages_crawled` | Total pages scanned for site | `4` |
| `time_taken_sec` | Processing duration in seconds | `1.45` |
| `status` | Extraction status | `completed` / `no_data` / `failed` |

---

## 🛠️ Tech Stack

- **Core**: Python 3.10+
- **HTTP Client**: `requests` with rotated headers & SSL fallback
- **HTML Parsing**: `BeautifulSoup4` + `lxml`
- **Markdown Processing**: `markdownify`
- **WHOIS Metadata**: `python-whois`
- **Database**: SQLite 3 (WAL mode)
- **Web Framework**: Flask + `flask-cors`
- **Integrations**: `pyairtable`
- **Concurrency**: `concurrent.futures.ThreadPoolExecutor`

---

## 📦 Installation

1. **Clone Repository**:
   ```bash
   git clone https://github.com/Vipul07345/website-intelligence-extractor.git
   cd website-intelligence-extractor
   ```

2. **Create Virtual Environment**:
   ```bash
   python -m venv venv
   # On Windows:
   venv\Scripts\activate
   # On Linux/macOS:
   source venv/bin/activate
   ```

3. **Install Dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

---

## ⚙️ Configuration

Copy `.env.example` to `.env` and fill in your integration credentials:

```bash
cp .env.example .env
```

`.env` configuration file:
```env
# Airtable Integration Credentials
AIRTABLE_KEY=your_airtable_personal_access_token
AIRTABLE_BASE=your_airtable_base_id
AIRTABLE_TABLE=your_airtable_table_name

# Webhook Server Settings
PORT=5000
HOST=0.0.0.0
```

---

## 🚀 Usage Examples

### 1. Main Queue Processor (CLI)

Add URLs to `input/urls.csv` (or specify custom path) and run:

```bash
# Run batch scraper with 12 parallel threads
python run.py --threads 12

# Fast bulk scraping (20 threads, depth 2)
python run.py --threads 20 --depth 2 --batch-size 30 --export
```

### 2. Export SQLite Database to CSV

```bash
python run.py --export-only --output output/emails.csv --flat output/emails_flat.csv
```

### 3. Webhook Server (`webhook_server.py`)

Start the Flask webhook microservice on port 5000:

```bash
python webhook_server.py
```

Trigger scraping on-demand via `POST` request:

```bash
curl -X POST http://localhost:5000/scrape \
  -H "Content-Type: application/json" \
  -d '{"website": "https://example.com", "depth": 1}'
```

---

## 📄 Example Input & Output

### Input (`examples/input.csv`)
```csv
website
https://example.com
https://openai.com
https://github.com
```

### Output (`examples/sample_output.json`)
```json
[
  {
    "website": "https://example.com",
    "domain": "example.com",
    "status": "completed",
    "timestamp": "2026-08-16 10:00:00",
    "time_taken_sec": 1.45,
    "pages_crawled": 3,
    "domain_created_at": "1995-08-13",
    "domain_expires_at": "2027-08-13",
    "domain_age_years": "31.0 years (11326 days)",
    "emails": ["contact@example.com", "support@example.com"],
    "phones": ["+1 (800) 555-0199"],
    "addresses": ["100 Innovation Way, Suite 400, San Francisco, CA 94105"],
    "social_links": {
      "linkedin": "https://linkedin.com/company/example",
      "facebook": "https://facebook.com/example",
      "instagram": "https://instagram.com/example",
      "twitter": "https://twitter.com/example",
      "youtube": "https://youtube.com/c/example",
      "github": "https://github.com/example",
      "tiktok": ""
    },
    "homepage_markdown": "# Welcome to Example\n\nExample Domain is used for illustrative examples in documents."
  }
]
```

---

## ⚡ Airtable Integration

Run `bulk_email_scraper.py` directly against an Airtable base to ingest records and write back enriched intelligence:

```bash
python bulk_email_scraper.py \
  --airtable-key YOUR_AIRTABLE_PAT \
  --airtable-base YOUR_BASE_ID \
  --airtable-table "Leads" \
  --airtable-col "Website" \
  --write-back
```

---

## 🔗 n8n Webhook Integration

1. Start `webhook_server.py` (`http://localhost:5000`).
2. Add an **HTTP Request** node in n8n:
   - **Method**: `POST`
   - **URL**: `http://localhost:5000/scrape`
   - **Body (JSON)**:
     ```json
     {
       "website": "={{ $json.Website }}",
       "record_id": "={{ $json.id }}",
       "depth": 1
     }
     ```
3. When invoked, the server scrapes the target domain and updates Airtable automatically.

---

## 📂 Project Structure

```
website-intelligence-extractor/
├── README.md
├── .gitignore
├── .env.example
├── requirements.txt
├── config.py
├── scraper.py
├── bulk_email_scraper.py
├── database.py
├── exporter.py
├── run.py
├── webhook_server.py
├── extractors/
│   ├── __init__.py
│   ├── email_extractor.py
│   ├── phone_extractor.py
│   ├── address_extractor.py
│   ├── social_extractor.py
│   ├── whois_extractor.py
│   └── markdown_extractor.py
├── examples/
│   ├── input.csv
│   └── sample_output.json
└── docs/
    └── architecture.md
```

---

## 🔒 Security & Privacy

- **No Stored Credentials**: All secret tokens, API keys, and database files are excluded via `.gitignore`.
- **Environment Variable Scoping**: Configuration parameters are loaded strictly from `.env` or process environment variables.
- **Data Filtering**: Excludes dummy emails, placeholder phone numbers, and analytics keys (Sentry/Mixpanel).

---

## ⚠️ Limitations & Responsible Crawling

- **Rate Limiting**: Built-in request delays (`0.2s - 0.8s`) prevent aggressive polling.
- **Public Data Only**: Scrapes publicly accessible HTML pages and open domain registries.
- **CAPTCHA & JS Rendering**: For sites heavily protected by Cloudflare CAPTCHAs or complex dynamic JavaScript single-page apps, headless browsers like Playwright or Puppeteer can be integrated.

---

## 🔮 Future Improvements

- [ ] Headless browser support (Playwright / Selenium) for JavaScript-heavy SPAs.
- [ ] Async HTTP fetching via `aiohttp` for higher network concurrency.
- [ ] LLM-assisted contact information extraction and company categorization.
- [ ] Export directly to PostgreSQL / MongoDB databases.

---

## 👤 Author

**Vipul Keerthi**
- GitHub: [@Vipul07345](https://github.com/Vipul07345)

---

*License: MIT - Free for personal and commercial use.*
