# 🏗️ Website Intelligence Extractor - Architecture

This document describes the architectural design, system components, data processing pipeline, and integration interfaces for the **Website Intelligence Extractor**.

---

## 🌟 System Overview

Website Intelligence Extractor is an automated data extraction and domain intelligence tool engineered for high-concurrency web scraping. It converts raw, unstructured website content into normalized contact records, social profiles, domain WHOIS metadata, and clean Markdown text summaries.

```
                  ┌───────────────────────────────┐
                  │    Target Website URLs        │
                  └──────────────┬────────────────┘
                                 │
                                 ▼
                  ┌───────────────────────────────┐
                  │  URL Ingestion & SQLite Queue │
                  └──────────────┬────────────────┘
                                 │
                                 ▼
                  ┌───────────────────────────────┐
                  │ Worker Thread Pool (Parallel) │
                  └──────────────┬────────────────┘
                                 │
        ┌────────────────────────┼────────────────────────┐
        │                        │                        │
        ▼                        ▼                        ▼
┌──────────────┐         ┌──────────────┐         ┌──────────────┐
│  HTTP / WAF  │         │ Known Paths  │         │    WHOIS     │
│ Fetch Engine │         │  Crawler     │         │ Metadata     │
└───────┬──────┘         └───────┬──────┘         └───────┬──────┘
        │                        │                        │
        └────────────────────────┼────────────────────────┘
                                 │
                                 ▼
                  ┌───────────────────────────────┐
                  │      Extraction Engine        │
                  ├───────────────────────────────┤
                  │ • Email Extractor (Cloudflare)│
                  │ • Phone Extractor (Country)   │
                  │ • Address Extractor (Schema)  │
                  │ • Social Extractor            │
                  │ • Markdown Extractor          │
                  └──────────────┬────────────────┘
                                 │
                                 ▼
                  ┌───────────────────────────────┐
                  │     SQLite Persistence DB     │
                  └──────────────┬────────────────┘
                                 │
        ┌────────────────────────┼────────────────────────┐
        │                        │                        │
        ▼                        ▼                        ▼
┌──────────────┐         ┌──────────────┐         ┌──────────────┐
│  CSV / JSON  │         │   Airtable   │         │ n8n Webhook  │
│   Export     │         │ Writeback    │         │ Server API   │
└──────────────┘         └──────────────┘         └──────────────┘
```

---

## 🧩 Core Architecture & Components

### 1. Configuration & Global State (`config.py`)
- Defines directory structures (`data/`, `input/`, `output/`).
- Manages standard WAF bypass HTTP headers, rotated User-Agent strings, timeout rules, and thread pool settings.
- Reads runtime credentials from environment variables (`AIRTABLE_KEY`, `AIRTABLE_BASE`, `AIRTABLE_TABLE`).

### 2. SQLite Resumable Storage Engine (`database.py`)
- Operates using **SQLite Write-Ahead Logging (WAL)** mode for safe concurrent thread access.
- Uses thread locking (`threading.Lock`) to serialize write transactions across worker threads.
- Maintains two core tables:
  - `websites`: Task queue tracking URL, domain, processing state (`pending`, `processing`, `completed`, `no_data`, `failed`), retry counters, WHOIS metadata, and execution timing.
  - `extracted_results`: Deduplicated extracted entity records linking 1-to-1 with `websites`.

### 3. Extraction Engine (`extractors/`)
Decoupled modular extractors extract structured data from raw HTML and JavaScript AST bundles:
- `email_extractor.py`: Identifies standard emails, de-obfuscates `user[at]domain[dot]com`, decodes Cloudflare `data-cfemail` hex arrays, and filters out noise (e.g. Sentry DSN keys, image retina `@2x` names, vendor domains).
- `phone_extractor.py`: Extracts `<a href="tel:...">` links, Schema.org `telephone` metadata, and formatted text patterns. Normalizes phone numbers with country codes (`+1`, `+91`, `+44`).
- `address_extractor.py`: Parses Schema.org `PostalAddress` JSON-LD blocks and matches physical street address entities.
- `social_extractor.py`: Extracts verified profile links for LinkedIn, Facebook, Instagram, Twitter/X, YouTube, GitHub, and TikTok while ignoring share/intent URLs.
- `whois_extractor.py`: Queries domain registration databases to compute creation dates, expiry dates, and domain age.
- `markdown_extractor.py`: Strips scripts/styles/SVGs and converts homepage DOM trees to clean Markdown using `markdownify`.

### 4. Crawler Engine (`scraper.py`)
- Fetches target URLs with fast HTTP timeouts (7s) to prevent hanging.
- Discovers internal `/contact`, `/about`, `/team` links dynamically and scrapes external JavaScript bundle files (`.js` chunks) to extract contact details hidden in single-page apps (SPA / React / Vue).

### 5. Webhook Server (`webhook_server.py`)
- Lightweight Flask microservice enabling real-time on-demand scraping via HTTP `POST /scrape`.
- Receives JSON payloads, invokes scraping logic, and optionally syncs results directly back to Airtable bases or n8n workflow engines.

---

## 🔒 Security Architecture
- Zero hardcoded credentials or API keys.
- Strictly isolated `.env` environment variables.
- Comprehensive `.gitignore` protecting databases, generated datasets, and local input files from being committed to source control.
