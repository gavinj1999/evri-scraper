#!/bin/bash
cd /Users/gavin/evri-scraper
export $(grep -v '^#' .env | xargs)
/usr/bin/python3 auto_scrape_all.py "$@" 2>&1 | tee -a logs/scrape.log

# Post result to n8n webhook
if [ $? -eq 0 ]; then
    curl -s -X POST "$N8N_WEBHOOK_URL" \
        -H "Content-Type: application/json" \
        -d "{\"status\":\"success\",\"timestamp\":\"$(date -u +%Y-%m-%dT%H:%M:%SZ)\",\"args\":\"$*\"}"
else
    curl -s -X POST "$N8N_WEBHOOK_URL" \
        -H "Content-Type: application/json" \
        -d "{\"status\":\"error\",\"timestamp\":\"$(date -u +%Y-%m-%dT%H:%M:%SZ)\",\"args\":\"$*\"}"
fi
