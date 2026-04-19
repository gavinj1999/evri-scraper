#!/usr/bin/env python3
"""Tiny HTTP trigger server for the Evri scraper.
Listens on localhost:18790, runs scraper on request, posts result to Discord via n8n.

Usage:
  GET /scrape?date=today        → scrape today
  GET /scrape?date=yesterday    → scrape yesterday
  GET /scrape?date=2026-04-04   → scrape specific date
  GET /scrape                   → scrape all available dates
  GET /health                   → health check
"""
import http.server
import subprocess
import json
import urllib.request
import ssl
import os
import sys
from pathlib import Path
from urllib.parse import urlparse, parse_qs

PORT = 18790
SCRAPER_DIR = Path(__file__).parent
API_KEY = 'evri-trigger-a86e5acabd'  # simple auth token

def load_env():
    env_path = SCRAPER_DIR / '.env'
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip())

load_env()

class ScrapeHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)

        # Simple auth check
        key = params.get('key', [''])[0]
        if parsed.path == '/health':
            self.respond(200, {'status': 'ok', 'service': 'evri-scraper'})
            return

        if key != API_KEY:
            self.respond(403, {'error': 'invalid key'})
            return

        if parsed.path == '/scrape':
            date = params.get('date', [''])[0]
            self.respond(200, {'triggered': True, 'date': date or 'all'})
            # Run scraper in background (response already sent)
            self.run_scrape(date)
            return

        self.respond(404, {'error': 'not found'})

    def run_scrape(self, date):
        cmd = [sys.executable, 'auto_scrape_all.py']
        if date:
            cmd.extend(['--date', date])
        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=300,
                cwd=str(SCRAPER_DIR),
                env={**os.environ}
            )
            output = result.stdout[-2000:] if result.stdout else ''
            print(f'[trigger] Scrape complete: exit={result.returncode}', flush=True)
            if result.stderr:
                print(f'[trigger] stderr: {result.stderr[-500:]}', flush=True)
        except subprocess.TimeoutExpired:
            output = 'ERROR: Scraper timed out after 5 minutes'
            print(f'[trigger] {output}', flush=True)
        except Exception as e:
            output = f'ERROR: {e}'
            print(f'[trigger] {output}', flush=True)

    def respond(self, code, data):
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def log_message(self, format, *args):
        print(f'[trigger] {args[0]}', flush=True)

if __name__ == '__main__':
    server = http.server.HTTPServer(('127.0.0.1', PORT), ScrapeHandler)
    print(f'[trigger] Evri scrape trigger server on http://127.0.0.1:{PORT}', flush=True)
    print(f'[trigger] Test: curl "http://127.0.0.1:{PORT}/scrape?date=today&key={API_KEY}"', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\n[trigger] Shutting down', flush=True)
        server.server_close()
