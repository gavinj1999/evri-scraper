#!/usr/bin/env python3
"""
Evri Android Manifest Scraper — single date scraper (standalone version)
Navigates Evri Courier app via ADB, reads manifests, uploads to dashboard.
Migrated from OpenClaw workspace. Uses .env for config.

Usage:
    python3 android_manifest_scraper.py                    # yesterday (default)
    python3 android_manifest_scraper.py --date 2026-03-14
    python3 android_manifest_scraper.py --rounds 596434
"""
import subprocess, time, re, json, urllib.request, ssl, sys, argparse, os
from datetime import date, timedelta
from collections import Counter
from pathlib import Path
import xml.etree.ElementTree as ET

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

# ── Config ────────────────────────────────────────────────────────────────────
API_URL  = f'{DASHBOARD_URL}/api/manifest-upload'
ROUNDS   = ['596434', '598208']
EVRI_PKG = 'com.hermescourier.app'
EVRI_DIR = Path(__file__).parent

BARCODE_RE = re.compile(r'^[A-Z][A-Z0-9]{15}$')
PC_RE      = re.compile(r',\s*([A-Z]{1,2}\d[\dA-Z]?\s+\d[A-Z]{2})$', re.I)
FLAGS      = {'NDAY','2DAY','SAT','SUN','POD','ETA','HSIG','PODNDAY','2DAYPOD'}
STATUS_SET = {'Delivered/collected','Unable to deliver/collect','Carry forward',
              'Undelivered','Cannot deliver','Awaiting delivery'}

# ── ADB ───────────────────────────────────────────────────────────────────────
def adb(*args):
    subprocess.run(['adb','shell']+list(args), capture_output=True, timeout=10)

def tap(x, y): adb('input','tap',str(x),str(y))

def dump(path='/tmp/evri_ui.xml'):
    subprocess.run(['adb','shell','uiautomator','dump','/sdcard/evri_ui.xml'], capture_output=True)
    subprocess.run(['adb','pull','/sdcard/evri_ui.xml',path], capture_output=True)
    return ET.parse(path)

def find_center(tree, target, partial=False):
    """First element matching target with non-zero bounds -> (cx, cy)."""
    for el in tree.iter():
        t = el.get('text','')
        if (partial and target in t) or (not partial and t == target):
            nums = list(map(int, re.findall(r'\d+', el.get('bounds',''))))
            if len(nums)==4 and (nums[2]-nums[0]) > 2:
                return (nums[0]+nums[2])//2, (nums[1]+nums[3])//2
    return None

def tap_find(tree, target, partial=False, wait=0.8):
    pos = find_center(tree, target, partial)
    if pos:
        tap(*pos)
        time.sleep(wait)
    return pos

def texts_from(tree):
    return [el.get('text','').strip() for el in tree.iter() if el.get('text','').strip()]

def device_connected():
    r = subprocess.run(['adb','devices'], capture_output=True, text=True)
    return any('\tdevice' in l for l in r.stdout.splitlines())

# ── Navigation ────────────────────────────────────────────────────────────────
def launch_evri():
    subprocess.run(['adb','shell','monkey','-p', EVRI_PKG,
                   '-c','android.intent.category.LAUNCHER','1'], capture_output=True)
    time.sleep(3.5)

def go_to_manage_manifests():
    """Navigate: Home -> More -> Manifests -> Manage manifests."""
    adb('input','keyevent','KEYCODE_WAKEUP')
    time.sleep(0.3)
    launch_evri()
    tree = dump()
    tap_find(tree, 'More', wait=1.5)
    tree = dump()
    tap_find(tree, 'Manifests', wait=1.5)
    tree = dump()
    tap_find(tree, 'Manage manifests', wait=1.5)

# ── Manifest loading ──────────────────────────────────────────────────────────
def load_round_manifest(round_num, dd_mm_yyyy):
    """Select round + date, tap Detailed view. Returns texts list."""
    # --- Round selector ---
    tree = dump()
    tap_find(tree, 'Round number', partial=True, wait=1.5)  # opens dropdown

    tree = dump()
    tap_find(tree, round_num, wait=1.5)  # picks round

    # --- Manifest date selector ---
    tree = dump()
    if not tap_find(tree, 'Manifest Select', partial=False, wait=2.0):
        # Already has a manifest selected — try tapping anything starting with 'Manifest '
        for el in tree.iter():
            t = el.get('text','')
            if t.startswith('Manifest ') and not t.startswith('Manifest S'):
                nums = list(map(int, re.findall(r'\d+', el.get('bounds',''))))
                if len(nums)==4 and (nums[2]-nums[0]) > 2:
                    tap((nums[0]+nums[2])//2, (nums[1]+nums[3])//2)
                    time.sleep(2.0)
                    break

    tree = dump()
    pos = find_center(tree, dd_mm_yyyy, partial=True)
    if not pos:
        available = [el.get('text','') for el in tree.iter()
                     if re.match(r'\d{2}/\d{2}/\d{4}', el.get('text',''))]
        print(f"   Date {dd_mm_yyyy} not found. Available: {available[:5]}")
        return []
    tap(*pos)
    time.sleep(1.5)

    # --- Detailed view ---
    tree = dump()
    if not tap_find(tree, 'Detailed view', wait=4.0):
        print("   'Detailed view' not found -- may already be on detailed view")

    return texts_from(dump())

# ── Parsing ───────────────────────────────────────────────────────────────────
UI_CHROME = {'Manage manifests - Manifests','Manage Manifests','View your parcel manifests',
             'Home','Training','Services','More','Detailed view','Summary view'}

def parse_manifest(texts, round_num, iso_date):
    data = [t for t in texts
            if t not in UI_CHROME
            and not t.endswith('manifest items')
            and not t.startswith('Round number')
            and not (t.startswith('Manifest ') and '·' in t)]
    parcels, i = [], 0
    while i < len(data):
        t = data[i]
        if t in STATUS_SET:
            addr_full = data[i+1] if i+1 < len(data) else ''
            m = PC_RE.search(addr_full)
            if not m: i += 1; continue
            postcode = m.group(1).upper().replace('  ',' ')
            address  = addr_full[:m.start()].rstrip(', ')
            barcode, ptype, sender, flag = '', '', '', ''
            j = i + 2
            if j < len(data) and BARCODE_RE.match(data[j]): barcode = data[j]; j += 1
            if j < len(data) and '·' in data[j]:
                p = data[j].split('·', 1); ptype, sender = p[0].strip(), p[1].strip(); j += 1
            if j < len(data) and data[j] in FLAGS: flag = data[j]; j += 1
            parcels.append({'round':round_num,'date':iso_date,'status':t,
                           'address':address,'postcode':postcode,'barcode':barcode,
                           'type':ptype,'sender':sender,'flag':flag})
            i = j
        else:
            i += 1
    return parcels

# ── Upload ────────────────────────────────────────────────────────────────────
def upload(round_num, iso_date, parcels):
    lines = []
    for p in parcels:
        if p['type'] == 'Collection':
            lines.append(f"{p['address']}, {p['postcode']} Collection · {p['sender']}")
        elif p['barcode']:
            line = f"{p['address']}, {p['postcode']} {p['barcode']} {p['type']} · {p['sender']}"
            if p['flag']: line += f" {p['flag']}"
            lines.append(line)
    if not lines: return {'error': 'no parcels to upload'}
    text = ' '.join(lines)
    req  = urllib.request.Request(
        f"{API_URL}?round={round_num}&date={iso_date}",
        data=text.encode(), method='POST',
        headers={'X-Api-Key': API_KEY, 'Content-Type': 'text/plain'})
    ctx = ssl._create_unverified_context() if DASHBOARD_URL.startswith('https://localhost') else None
    return json.loads(urllib.request.urlopen(req, context=ctx).read())

# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--date',   default='yesterday',
                        help='YYYY-MM-DD | today | yesterday')
    parser.add_argument('--rounds', default=','.join(ROUNDS))
    args = parser.parse_args()

    iso = ((date.today() - timedelta(days=1)).strftime('%Y-%m-%d') if args.date=='yesterday'
           else date.today().strftime('%Y-%m-%d') if args.date=='today'
           else args.date)
    y, m, d   = iso.split('-')
    dd_mm_yy  = f"{d}/{m}/{y}"
    rounds    = [r.strip() for r in args.rounds.split(',')]

    print(f"[scraper] Evri Manifest Scraper  date={iso}  rounds={rounds}")
    if not device_connected():
        print("[error] No Android device connected"); sys.exit(1)

    t0 = time.time()
    all_parcels = []

    for i, round_num in enumerate(rounds):
        print(f"\n[round] {round_num} -- {dd_mm_yy}")
        go_to_manage_manifests()
        texts   = load_round_manifest(round_num, dd_mm_yy)
        hdr     = next((t for t in texts if 'manifest items' in t), '?')
        barcodes= sum(1 for t in texts if BARCODE_RE.match(t))
        print(f"   App: {hdr}  dump: {barcodes} barcodes")

        parcels = parse_manifest(texts, round_num, iso)
        if not parcels:
            print("   Nothing parsed"); continue

        types    = Counter(p['type'] for p in parcels if p['type'])
        statuses = Counter(p['status'] for p in parcels)
        print(f"   OK {len(parcels)} parcels: {dict(types)}")
        print(f"      {dict(statuses)}")

        result = upload(round_num, iso, parcels)
        print(f"   Result: {result}")
        all_parcels.extend(parcels)

    elapsed = time.time() - t0
    print(f"\n[done] {elapsed:.0f}s -- {len(all_parcels)} parcels total")

    out = str(EVRI_DIR / f'scraped_{iso}.json')
    with open(out, 'w') as f: json.dump(all_parcels, f, indent=2)
    print(f"   Saved: {out}")

if __name__ == '__main__':
    main()
