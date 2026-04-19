#!/bin/bash
# Morning Evri polling wrapper.
# Called every 5 min from 06:45 by launchd. Exits early if:
#   - Today is Sunday (no rounds run on Sundays)
#   - Yesterday's manifests for both rounds already captured
# Otherwise runs the scraper for yesterday.

cd /Users/gavin/evri-scraper

mkdir -p logs

# Skip Sundays (date +%u: Mon=1 ... Sun=7)
if [ "$(date +%u)" = "7" ]; then
    echo "[$(date '+%F %T')] Sunday — skipping" >> logs/morning-poll.log
    exit 0
fi

YESTERDAY=$(date -v-1d +%Y-%m-%d)

# Yesterday was Sunday? Then nothing to scrape.
if [ "$(date -v-1d +%u)" = "7" ]; then
    echo "[$(date '+%F %T')] Yesterday ($YESTERDAY) was Sunday — skipping" >> logs/morning-poll.log
    exit 0
fi

# Check bulk_import_results.json: are both rounds done for yesterday?
ALL_DONE=$(/usr/bin/python3 -c "
import json
yesterday = '$YESTERDAY'
rounds = ['596434', '598208']
seen_ok = set()
try:
    with open('bulk_import_results.json') as f:
        for line in f:
            try:
                e = json.loads(line)
                if e.get('date') == yesterday and e.get('ok'):
                    seen_ok.add(str(e.get('round')))
            except: pass
except FileNotFoundError:
    pass
print('YES' if all(r in seen_ok for r in rounds) else 'NO')
")

if [ "$ALL_DONE" = "YES" ]; then
    echo "[$(date '+%F %T')] Yesterday ($YESTERDAY) already complete — skipping" >> logs/morning-poll.log
    exit 0
fi

echo "[$(date '+%F %T')] Yesterday ($YESTERDAY) not yet captured — running scraper" >> logs/morning-poll.log
exec /Users/gavin/evri-scraper/run_scrape.sh --date yesterday
