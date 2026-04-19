#!/usr/bin/env python3
"""
Evri Day Image Parser (standalone version)
Reads 'first drop', 'last drop', and 'summary' screenshots
and logs the data to SQLite + daily_summaries.
Usage: python3 parse_day_images.py '<json_data>'
"""
import sys, json, sqlite3, re, subprocess
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).parent / 'evri.db'

def analyse_image(path: str, prompt: str) -> str:
    """Placeholder for image analysis — actual extraction happens externally."""
    return ""

def parse_time(text: str):
    """Extract HH:MM time from OCR text."""
    matches = re.findall(r'\b(\d{1,2}):(\d{2})\b', text)
    for h, m in matches:
        if 0 <= int(h) <= 23 and 0 <= int(m) <= 59:
            return f"{int(h):02d}:{int(m):02d}"
    return None

def parse_summary_counts(text: str):
    """Parse delivery/collection counts from summary screen text."""
    deliveries = {'successful': 0, 'carry_forward': 0, 'cannot_deliver': 0}
    collections = {'successful': 0, 'carry_forward': 0, 'cannot_collect': 0}

    lines = text.lower().split('\n')
    for i, line in enumerate(lines):
        nums = re.findall(r'\d+', line)
        if not nums: continue
        n = int(nums[0])

        if 'successful' in line and i > 0 and 'collection' not in lines[max(0,i-3):i+1]:
            deliveries['successful'] = n
        elif 'carry forward' in line or 'carry_forward' in line:
            deliveries['carry_forward'] = n
        elif 'cannot deliver' in line or 'cannot_deliver' in line:
            deliveries['cannot_deliver'] = n

    return deliveries, collections

def log_to_db(date: str, first_time: str, last_time: str, first_addr: str, last_addr: str,
              deliveries: dict, collections: dict, earnings: float = None):
    db = sqlite3.connect(str(DB_PATH))

    # Daily summary
    db.execute("INSERT OR REPLACE INTO daily_summaries (date, deliveries, collections) VALUES (?,?,?)",
               (date, json.dumps(deliveries), json.dumps(collections)))

    # Time log entries
    if first_time:
        h, m = map(int, first_time.split(':'))
        ts = int(datetime.strptime(f"{date} {first_time}", '%Y-%m-%d %H:%M').timestamp())
        db.execute("DELETE FROM time_log WHERE date=? AND event='first_delivery'", (date,))
        db.execute("INSERT INTO time_log (timestamp, event, date, lat, lon) VALUES (?,?,?,?,?)",
                   (ts, 'first_delivery', date, None, None))

    if last_time:
        ts = int(datetime.strptime(f"{date} {last_time}", '%Y-%m-%d %H:%M').timestamp())
        db.execute("DELETE FROM time_log WHERE date=? AND event='last_delivery'", (date,))
        db.execute("INSERT INTO time_log (timestamp, event, date, lat, lon) VALUES (?,?,?,?,?)",
                   (ts, 'last_delivery', date, None, None))

    db.commit()
    db.close()

    # Calculate hourly rate
    result = {
        'date': date,
        'first_delivery': first_time,
        'last_delivery': last_time,
        'first_address': first_addr,
        'last_address': last_addr,
        'deliveries': deliveries,
        'collections': collections,
        'earnings': earnings,
    }

    if first_time and last_time and earnings:
        h1, m1 = map(int, first_time.split(':'))
        h2, m2 = map(int, last_time.split(':'))
        mins = (h2*60+m2) - (h1*60+m1)
        if mins > 0:
            hrs = mins / 60
            result['active_hours'] = round(hrs, 2)
            result['hourly_rate'] = round(earnings / hrs, 2)

    return result

if __name__ == '__main__':
    if len(sys.argv) > 1:
        data = json.loads(sys.argv[1])
        result = log_to_db(
            date=data['date'],
            first_time=data.get('first_time'),
            last_time=data.get('last_time'),
            first_addr=data.get('first_addr', ''),
            last_addr=data.get('last_addr', ''),
            deliveries=data.get('deliveries', {}),
            collections=data.get('collections', {}),
            earnings=data.get('earnings'),
        )
        print(json.dumps(result, indent=2))
    else:
        print("Usage: parse_day_images.py '<json_data>'")
        sys.exit(1)
