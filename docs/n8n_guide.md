# n8n Integration Guide for Website Intelligence Extractor

This guide explains how to connect your n8n workflow to the Website Intelligence Extractor Webhook Server.

## Prerequisites
1. **Start the Webhook Server**:
   Run `python webhook_server.py` on your server or local machine.
2. **Expose Server (if using n8n cloud)**:
   If your n8n instance is running in the cloud, use **ngrok** to expose local port 5000:
   ```bash
   ngrok http 5000
   ```
   Copy the HTTPS forwarding URL (e.g., `https://your-domain.ngrok-free.app`).

## n8n Workflow Configuration

### 1. Add an "HTTP Request" Node
- **Method**: `POST`
- **URL**: `http://localhost:5000/scrape` (or your ngrok / public URL)
- **Send Body**: `True`
- **Body Content Type**: `JSON`
- **Specify Body**: `Using Fields Below`

### 2. Configure Body Parameters
Add the following payload fields:
- **`website`**: The target URL to scrape (e.g., pulling from an Airtable or Google Sheets node).
- **`record_id`**: The optional Airtable Record ID (to update the corresponding row).
- **`depth`**: `1` (or `2` for deeper crawl).

### 3. Response Format
The webhook node returns structured JSON response:
```json
{
  "status": "success",
  "website": "https://example.com",
  "emails_found": 2,
  "emails": ["info@example.com", "contact@example.com"],
  "phones_found": 1,
  "phones": ["+1 (800) 555-0199"],
  "addresses": ["100 Innovation Way, San Francisco, CA"],
  "social_links": {
    "linkedin": "https://linkedin.com/company/example"
  },
  "airtable_updated": true
}
```

## Complete Workflow Pattern
1. **Trigger**: Airtable "New Record" or "Record Updated".
2. **HTTP Request Node**: Passes the website URL and `record_id` to `webhook_server.py`.
3. **Extraction & Update**: Python server extracts intelligence and updates Airtable directly.
4. **Finish**: n8n proceeds to downstream automation.
