from flask import Flask, request, jsonify
from flask_cors import CORS
import logging
from bulk_email_scraper import scrape_domain, update_airtable_record

app = Flask(__name__)
CORS(app)

import os

# Config - Loaded from environment variables or passed in the request
AIRTABLE_KEY = os.getenv("AIRTABLE_KEY", "")
AIRTABLE_BASE = os.getenv("AIRTABLE_BASE", "")
AIRTABLE_TABLE = os.getenv("AIRTABLE_TABLE", "")

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

@app.route("/scrape", methods=["POST"])
def webhook():
    data = request.json
    if not data:
        return jsonify({"error": "No JSON payload provided"}), 400
    
    website = data.get("website")
    record_id = data.get("record_id") # Optional: If provided, will update Airtable
    depth = data.get("depth", 1)
    
    if not website:
        return jsonify({"error": "Missing 'website' field"}), 400
    
    log.info(f"Webhook received request for: {website}")
    
    try:
        # 1. Scrape
        result = scrape_domain(website, depth=depth, record_id=record_id)
        
        # 2. Update Airtable if record_id exists
        airtable_key = data.get("airtable_key") or AIRTABLE_KEY
        airtable_base = data.get("airtable_base") or AIRTABLE_BASE
        airtable_table = data.get("airtable_table") or AIRTABLE_TABLE

        if record_id and airtable_key and airtable_base and airtable_table and (result["emails"] or result.get("phones") or result.get("addresses")):
            update_airtable_record(
                airtable_key,
                airtable_base,
                airtable_table,
                record_id,
                result
            )
            log.info(f"Airtable record {record_id} updated for {website}")
        
        return jsonify({
            "status": "success",
            "website": website,
            "emails_found": len(result["emails"]),
            "emails": result["emails"],
            "phones_found": len(result.get("phones", [])),
            "phones": result.get("phones", []),
            "addresses": result.get("addresses", []),
            "social_links": result.get("social_links", {}),
            "airtable_updated": bool(record_id and (result["emails"] or result.get("phones") or result.get("addresses")))
        })
        
    except Exception as e:
        log.error(f"Error processing webhook: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500

if __name__ == "__main__":
    # Run server on port 5000
    print("Webhook server is starting on http://localhost:5000")
    print("Endpoint: /scrape [POST]")
    print("Payload example: {\"website\": \"https://example.com\", \"record_id\": \"rec12345\"}")
    app.run(host="0.0.0.0", port=5000)
