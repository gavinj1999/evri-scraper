#!/usr/bin/env python3
"""
Evri Manifest Capture — macOS menubar app (standalone version)
Navigate the Evri app normally on your phone.
This app watches passively and auto-captures any manifest you view.
Migrated from OpenClaw workspace. Uses .env for config, n8n webhook for notifications.
"""
import rumps
import threading
import subprocess
import time
import re
import json
import ssl
import urllib.request
import os
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

# ── Load .env ─────────────────────────────────────────────────────────────────
def load_env():
    env_path = Path(__file__).parent / '.env'
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip())

load_env()

API_KEY       = os.environ.get('API_KEY', '')
DASHBOARD_URL = os.environ.get('DASHBOARD_URL', 'https://localhost')
N8N_WEBHOOK_URL = os.environ.get('N8N_WEBHOOK_URL', '')

# ── Config ────────────────────────────────────────────────────────────────────
API_URL   = f'{DASHBOARD_URL}/api/manifest-upload'
DUMP_PATH = '/tmp/evri_watch.xml'
EVRI_DIR  = Path(__file__).parent
LOG_PATH  = str(EVRI_DIR / 'capture_log.jsonl')
POLL_SEC  = 1.5   # seconds between polls

# ── ADB + parse helpers ───────────────────────────────────────────────────────
def adb_dump():
    """Pull UI dump from connected Android device. Returns ET tree or None."""
    r = subprocess.run(['adb','shell','uiautomator','dump','/sdcard/ev_watch.xml'],
                       capture_output=True, timeout=8)
    if r.returncode != 0: return None
    subprocess.run(['adb','pull','/sdcard/ev_watch.xml', DUMP_PATH],
                   capture_output=True, timeout=5)
    try:
        return ET.parse(DUMP_PATH)
    except Exception:
        return None

def texts(tree):
    return [el.get('text','').strip() for el in tree.iter() if el.get('text','').strip()]

def detect_manifest(tree):
    """
    Returns (round_num, iso_date, parcel_count) if phone is showing a manifest Detailed View.
    Returns None otherwise.
    """
    ts = texts(tree)
    ts_set = set(ts)

    # Must be in Evri app and on a Detailed View
    items_line = next((t for t in ts if re.match(r'^\d+ manifest items$', t)), None)
    if not items_line: return None

    # Handle both old format ("Round number 598208" as one node)
    # and new format ("Round number" + "598208" as separate nodes)
    round_num = None
    round_line = next((t for t in ts if t.startswith('Round number ')), None)
    if round_line:
        round_num = round_line.replace('Round number ', '').strip()
    else:
        # New layout: "Round number" label + ID in next sibling text node
        for i, t in enumerate(ts):
            if t.strip() == 'Round number' and i + 1 < len(ts):
                candidate = ts[i + 1].strip()
                if re.match(r'^\d{5,7}$', candidate):
                    round_num = candidate
                    break
    if not round_num:
        return None

    # Date: try "Manifest DD/MM/YYYY" first, then bare date anywhere in text list
    manifest_line = next((t for t in ts if re.search(r'\d{2}/\d{2}/\d{4}', t)), None)
    if not manifest_line: return None

    m = re.search(r'(\d{2})/(\d{2})/(\d{4})', manifest_line)
    if not m: return None
    iso_date = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"

    count = int(re.match(r'(\d+)', items_line).group(1))
    return round_num, iso_date, count

# ── Manifest parsing ──────────────────────────────────────────────────────────
BARCODE_RE = re.compile(r'^[A-Z][A-Z0-9]{15}$')
STATUS_SET = {'Delivered/collected','Unable to deliver/collect','Carry forward',
              'Undelivered','Cannot deliver','Awaiting delivery'}
FLAGS      = {'NDAY','2DAY','SAT','SUN','MON','TUE','WED','THU','FRI',
              'POD','ETA','HSIG','PODNDAY','2DAYPOD'}
PC_RE      = re.compile(r',\s*([A-Z]{1,2}\d[\dA-Z]?\s+\d[A-Z]{2})$', re.I)
UI_FILTER  = {'Manage manifests - Manifests','Manage Manifests','View your parcel manifests',
              'Home','Training','Services','More','Detailed view','Summary view',
              'Select round','Select manifest','Back','Features','Manifests'}

def parse_manifest(tree, round_num, iso_date):
    ts = texts(tree)
    data = [t for t in ts
            if t not in UI_FILTER
            and not re.match(r'^\d+ manifest items$', t)
            and not re.match(r'^Round number', t)
            and not (t.startswith('Manifest ') and '·' in t)]
    parcels, i = [], 0
    while i < len(data):
        t = data[i]
        if t in STATUS_SET:
            addr_full = data[i+1] if i+1 < len(data) else ''
            m = PC_RE.search(addr_full)
            if not m: i+=1; continue
            postcode = m.group(1).upper().replace('  ',' ')
            address  = addr_full[:m.start()].rstrip(', ')
            barcode=ptype=sender=flag=''
            j = i+2
            if j<len(data) and BARCODE_RE.match(data[j]): barcode=data[j]; j+=1
            if j<len(data) and '·' in data[j]:
                p=data[j].split('·',1); ptype,sender=p[0].strip(),p[1].strip(); j+=1
            if j<len(data) and data[j] in FLAGS: flag=data[j]; j+=1
            parcels.append({'round':round_num,'date':iso_date,'status':t,
                           'address':address,'postcode':postcode,'barcode':barcode,
                           'type':ptype,'sender':sender,'flag':flag})
            i=j
        else:
            i+=1
    return parcels

def build_upload_text(parcels):
    lines = []
    for p in parcels:
        addr = f"{p['address']}, {p['postcode']}"
        if p['type']=='Collection':
            lines.append(f"{addr} {p['barcode']} Collection · {p['sender']}")
        elif p['barcode']:
            line = f"{addr} {p['barcode']} {p['type']} · {p['sender']}"
            if p['flag']: line += f" {p['flag']}"
            lines.append(line)
    return ' '.join(lines)

MISBAND_URL = f'{DASHBOARD_URL}/api/misband-upload'

def upload(round_num, iso_date, parcels):
    text = build_upload_text(parcels)
    if not text: return {'error':'empty'}
    req = urllib.request.Request(
        f"{API_URL}?round={round_num}&date={iso_date}",
        data=text.encode(), method='POST',
        headers={'X-Api-Key':API_KEY,'Content-Type':'text/plain'})
    try:
        ctx = ssl._create_unverified_context() if DASHBOARD_URL.startswith('https://localhost') else None
        return json.loads(urllib.request.urlopen(
            req, context=ctx, timeout=15).read())
    except Exception as e:
        return {'error':str(e)}

def upload_misbands(round_num, iso_date, parcels):
    """Upload parcels that could not be delivered."""
    bad_statuses = {'Cannot deliver','Unable to deliver/collect','Undelivered'}
    bad = [p for p in parcels if p.get('status') in bad_statuses]
    if not bad: return {'ok': True, 'misbands': 0}
    payload = json.dumps({'round': round_num, 'date': iso_date, 'parcels': bad})
    req = urllib.request.Request(
        MISBAND_URL, data=payload.encode(), method='POST',
        headers={'X-Api-Key': API_KEY, 'Content-Type': 'application/json'})
    try:
        ctx = ssl._create_unverified_context() if DASHBOARD_URL.startswith('https://localhost') else None
        return json.loads(urllib.request.urlopen(
            req, context=ctx, timeout=15).read())
    except Exception as e:
        return {'error': str(e)}

def notify(title, msg):
    """macOS notification via osascript."""
    script = f'display notification "{msg}" with title "{title}"'
    subprocess.run(['osascript','-e',script], capture_output=True)

def play_sound(name='Funk'):
    """Play a macOS system sound."""
    subprocess.run(['afplay', f'/System/Library/Sounds/{name}.aiff'],
                   capture_output=True)

def notify_webhook(round_num, iso_date, parcel_count, status='captured'):
    """Post capture event to n8n webhook."""
    if not N8N_WEBHOOK_URL:
        return
    payload = json.dumps({
        'event': 'manifest_captured',
        'round': round_num,
        'date': iso_date,
        'parcels': parcel_count,
        'status': status,
        'timestamp': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
    })
    req = urllib.request.Request(
        N8N_WEBHOOK_URL, data=payload.encode(), method='POST',
        headers={'Content-Type': 'application/json'})
    try:
        urllib.request.urlopen(req, timeout=10)
    except Exception:
        pass

# ── Menubar app ───────────────────────────────────────────────────────────────
class EvriCapture(rumps.App):
    def __init__(self):
        super().__init__('P', quit_button='Quit')

        self.captured   = {}   # "round|date" -> parcel count
        self.last_seen  = None  # last (round, date) combo seen on screen
        self.hold_until = 0     # don't re-capture same manifest until this time
        self.phone_ok   = False
        self.session_count = 0

        self.status_item  = rumps.MenuItem('-- Waiting for phone...')
        self.session_item = rumps.MenuItem('Session: 0 captured')
        self.last_item    = rumps.MenuItem('Last: --')
        self.toggle_item  = rumps.MenuItem('Pause monitoring', callback=self.toggle)
        self.open_dash    = rumps.MenuItem('Open dashboard', callback=self.open_dashboard)

        self.menu = [
            self.status_item,
            self.session_item,
            self.last_item,
            None,
            self.toggle_item,
            self.open_dash,
            None,
        ]

        self.active = True
        self.already_notified = set()  # keys we've already told the user are done
        self._load_existing()
        t = threading.Thread(target=self._watch_loop, daemon=True)
        t.start()

    def _load_existing(self):
        """Load previously captured manifests from log."""
        if not os.path.exists(LOG_PATH): return
        with open(LOG_PATH) as f:
            for line in f:
                try:
                    r = json.loads(line)
                    key = f"{r['round']}|{r['date']}"
                    self.captured[key] = r.get('parcels', 0)
                except: pass

    def _watch_loop(self):
        consecutive_fails = 0
        while True:
            time.sleep(POLL_SEC)
            if not self.active:
                continue
            try:
                tree = adb_dump()
                if tree is None:
                    consecutive_fails += 1
                    if consecutive_fails > 3 and self.phone_ok:
                        self.phone_ok = False
                        rumps.notification('Evri Capture', '', 'Phone disconnected')
                        self._set_status('-- Phone not connected')
                    continue

                consecutive_fails = 0
                if not self.phone_ok:
                    self.phone_ok = True
                    self._set_status('-- Monitoring...')
                    rumps.notification('Evri Capture', '', 'Phone connected -- navigate to any manifest to capture')

                result = detect_manifest(tree)
                if not result:
                    self.last_seen = None
                    continue

                round_num, iso_date, item_count = result
                key = f"{round_num}|{iso_date}"

                # Skip if already captured recently or it's a new screen we haven't dwelt on
                if (round_num, iso_date) == self.last_seen:
                    # Already flagged this screen
                    if key in self.captured:
                        # Already captured — notify once per session
                        if key not in self.already_notified:
                            self.already_notified.add(key)
                            d,mo,y = iso_date.split('-')[2], iso_date.split('-')[1], iso_date.split('-')[0]
                            p = self.captured[key]
                            rumps.notification('Already captured',
                                               f"Round {round_num} - {d}/{mo}/{y}",
                                               f"{p} parcels -- move on to next date")
                            self._play('Glass')
                            self.title = 'OK'
                            threading.Timer(2, lambda: setattr(self, 'title', 'P')).start()
                        continue
                    # Not yet captured — wait for dwell before capturing
                    if time.time() < self.hold_until:
                        self.title = '...'  # show pending
                        continue
                    self.title = 'P'
                    self._capture(tree, round_num, iso_date, item_count, key)
                else:
                    # New manifest on screen — start dwell timer
                    self.last_seen = (round_num, iso_date)
                    self.hold_until = time.time() + 1.5  # wait 1.5s dwell before capturing
                    self.title = '...'

            except Exception as e:
                pass

    def _capture(self, tree, round_num, iso_date, item_count, key):
        """Parse and upload a manifest."""
        parcels = parse_manifest(tree, round_num, iso_date)
        if not parcels:
            return  # empty / parse failed — don't log

        result = upload(round_num, iso_date, parcels)
        upload_misbands(round_num, iso_date, parcels)  # fire-and-forget
        ok = result.get('ok', False)

        types = Counter(p['type'] for p in parcels if p['type'])
        summary = ', '.join(f"{v}x{k[:3]}" for k,v in sorted(types.items(), key=lambda x:-x[1]))
        d,mo,y = iso_date.split('-')[2], iso_date.split('-')[1], iso_date.split('-')[0]
        label = f"{d}/{mo}/{y}"

        if ok:
            self.captured[key] = len(parcels)
            self.session_count += 1
            msg = f"Round {round_num} - {label} -- {len(parcels)} parcels ({summary})"
            rumps.notification('Manifest Captured', '', msg)
            self._play('Hero')
            self.title = 'OK'
            threading.Timer(3, lambda: setattr(self, 'title', 'P')).start()
            # Log it
            with open(LOG_PATH,'a') as f:
                f.write(json.dumps({'round':round_num,'date':iso_date,
                                    'parcels':len(parcels),'ok':True,
                                    'ts':time.time()})+'\n')
            # Save complete per-day parcel index
            scraped_path = EVRI_DIR / f'scraped_{iso_date}.json'
            try:
                existing = json.loads(scraped_path.read_text()) if scraped_path.exists() else []
                # Keep other rounds, replace this round entirely
                other = [e for e in existing if str(e.get('round','')) != str(round_num)]
                this_round = [{
                    'round': round_num, 'date': iso_date,
                    'barcode':  p.get('barcode',''),
                    'type':     p.get('type',''),
                    'sender':   p.get('sender',''),
                    'address':  p.get('address',''),
                    'postcode': p.get('postcode',''),
                } for p in parcels]
                scraped_path.write_text(json.dumps(other + this_round))
            except Exception:
                pass

            # Update cumulative barcode index
            bc_index_path = EVRI_DIR / 'barcode_index.json'
            try:
                bc_index = json.loads(bc_index_path.read_text()) if bc_index_path.exists() else {}
                added = 0
                for p in parcels:
                    bc = p.get('barcode','')
                    if bc and bc not in bc_index and p.get('sender'):
                        bc_index[bc] = {
                            'sender': p['sender'], 'type': p.get('type',''),
                            'date': iso_date, 'round': round_num,
                            'address': p.get('address',''),
                        }
                        added += 1
                if added > 0:
                    bc_index_path.write_text(json.dumps(bc_index))
            except Exception:
                pass

            # Notify n8n webhook
            notify_webhook(round_num, iso_date, len(parcels), 'captured')

            self._set_status(f'-- Monitoring...')
            self._update_counts()
            self._set_last(f"{label} (R{round_num}) -- {len(parcels)}p")
        else:
            err = result.get('error','unknown')
            rumps.notification('Capture failed', '', f"{round_num}/{label}: {err}")

    def _play(self, sound='Funk'):
        threading.Thread(target=play_sound, args=(sound,), daemon=True).start()

    def _set_status(self, text):
        self.status_item.title = text

    def _set_last(self, text):
        self.last_item.title = f'Last: {text}'

    def _update_counts(self):
        self.session_item.title = f'Session: {self.session_count} captured ({len(self.captured)} total)'

    @rumps.clicked('Pause monitoring')
    def toggle(self, _):
        self.active = not self.active
        self.toggle_item.title = 'Resume monitoring' if not self.active else 'Pause monitoring'
        self._set_status('-- Paused' if not self.active else '-- Monitoring...')

    @rumps.clicked('Open dashboard')
    def open_dashboard(self, _):
        subprocess.run(['open', DASHBOARD_URL.replace('localhost', 'mrpicklewick.space') + '/dashboard'], capture_output=True)


if __name__ == '__main__':
    EvriCapture().run()
