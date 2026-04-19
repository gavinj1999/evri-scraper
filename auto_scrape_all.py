#!/usr/bin/env python3
"""
Evri Auto-Scrape All Manifests v3 — Standalone version
Migrated from OpenClaw workspace. Uses .env for credentials, n8n webhook for notifications.

UI flow confirmed 2026-03-16:
  - All elements in WebView — nothing is clickable via hierarchy except RadioButtons
  - Round picker opens at tap y=651, rounds are RadioButton at y=465,609,753
  - Tapping a round closes picker; Manifest Select appears at y=909
  - Manifest picker opens at tap y=909; all dates in DOM (real y-coords, no [0,0])
  - Tapping a date closes picker; detail view auto-loads, Detailed view tab appears
  - Scrolling down to load more parcels (detail view is a scrollable list)
  - Back key goes to Manifests menu — must re-enter Manage Manifests each time
"""
import subprocess, time, re, json, ssl, urllib.request, sys, argparse, os
from collections import Counter, OrderedDict, defaultdict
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

EVRI_EMAIL   = os.environ.get('EVRI_EMAIL', '')
EVRI_PASSWORD = os.environ.get('EVRI_PASSWORD', '')
API_KEY      = os.environ.get('API_KEY', '')
DASHBOARD_URL = os.environ.get('DASHBOARD_URL', 'https://localhost')
N8N_WEBHOOK_URL = os.environ.get('N8N_WEBHOOK_URL', '')

EVRI_PKG     = 'com.hermescourier.app'
API_URL      = f'{DASHBOARD_URL}/api/manifest-upload'
SKIP_ROUNDS  = {'598303', '593038'}
EVRI_DIR     = Path(__file__).parent
RESULTS_FILE = EVRI_DIR / 'bulk_import_results.json'
DUMP_PATH    = '/tmp/ev_auto.xml'

BARCODE_RE = re.compile(r'^[A-Z][A-Z0-9]{15}$')
STATUS_SET = {'Delivered/collected','Unable to deliver/collect','Carry forward',
              'Undelivered','Cannot deliver','Awaiting delivery'}
FLAGS      = {'NDAY','2DAY','SAT','SUN','MON','TUE','WED','THU','FRI',
              'POD','ETA','HSIG','PODNDAY','2DAYPOD'}
PC_RE      = re.compile(r',?\s*([A-Z]{1,2}\d[\dA-Z]?\s+\d[A-Z]{2})$', re.I)
UI_SKIP    = {
    'Manage manifests - Manifests','Manage Manifests','View your parcel manifests',
    'Home','Training','Services','More','Detailed view','Summary view',
    'Select round','Select manifest','Back','Features','Manifests',
    'Round number','Select','Manifest Select','Manifest',
    'Round number Select','manifest items',
}

# ── ADB ───────────────────────────────────────────────────────────────────────
def adb(*args, timeout=10):
    subprocess.run(['adb','shell']+list(args), capture_output=True, timeout=timeout)

def dump():
    subprocess.run(['adb','shell','uiautomator','dump','/sdcard/ev.xml'],
                   capture_output=True, timeout=15)
    subprocess.run(['adb','pull','/sdcard/ev.xml', DUMP_PATH],
                   capture_output=True, timeout=10)
    return ET.parse(DUMP_PATH)

def tap(x, y, wait=1.5):
    adb('input','tap',str(x),str(y))
    time.sleep(wait)

def back(wait=1.0):
    adb('input','keyevent','KEYCODE_BACK')
    time.sleep(wait)

def scroll_down(amount=400, y_start=1400):
    """Scroll down the detail view to reveal more parcels."""
    adb('input','swipe','540',str(y_start),'540',str(y_start-amount),'400')
    time.sleep(1.0)

def scroll_up_in_picker(amount=600):
    """Scroll up in manifest picker to reveal older dates (swipe up = scroll list down)."""
    adb('input','swipe','540','1600','540',str(1600-amount),'250')
    time.sleep(0.7)

def texts_all(tree):
    return [el.get('text','').strip() for el in tree.iter() if el.get('text','').strip()]

def rb_by_partial(tree, partial):
    """Find clickable RadioButton whose text contains `partial`. Returns (cx,cy) or None."""
    for el in tree.iter():
        if el.get('class','').endswith('RadioButton') and el.get('clickable')=='true':
            if partial in el.get('text',''):
                nums = list(map(int, re.findall(r'\d+', el.get('bounds',''))))
                if len(nums)==4 and nums[2]-nums[0]>10:
                    return (nums[0]+nums[2])//2, (nums[1]+nums[3])//2
    return None

# ── Screen detection ──────────────────────────────────────────────────────────
def clear_field():
    """Reliably clear any text field — select all then delete."""
    # Ctrl+A to select all (keyevent 29 with META_CTRL_ON)
    adb('input', 'keyevent', '--longpress', '67')  # long-press backspace
    time.sleep(0.2)
    # Belt and braces: move to end, then hammer backspace
    adb('input', 'keyevent', '123')  # KEYCODE_MOVE_END
    time.sleep(0.1)
    adb('input', 'keyevent', ' '.join(['67'] * 120))  # 120 backspaces
    time.sleep(0.3)

def fix_garbled_email(tree):
    """Detect and fix garbled email on login screen (e.g. 'user@gmail.commail.commail.com')."""
    for el in tree.iter():
        txt = el.get('text', '').strip()
        if '@' in txt and txt != EVRI_EMAIL:
            # Email field has wrong content — garbled or leftover
            print(f"  [login] Garbled email detected: '{txt}' — fixing", flush=True)
            # Tap the email field
            bounds = el.get('bounds', '')
            nums = list(map(int, re.findall(r'\d+', bounds)))
            if len(nums) == 4:
                cx = (nums[0] + nums[2]) // 2
                cy = (nums[1] + nums[3]) // 2
                tap(cx, cy, 0.5)
            else:
                tap(540, 1921, 0.5)
            clear_field()
            adb('input', 'text', EVRI_EMAIL)
            time.sleep(0.5)
            return True
    return False

def do_login():
    """Log in to the Evri app via ADB. Handles email -> password two-step form.
    Detects and fixes garbled email fields automatically."""
    print("  [login] Logging in...", flush=True)
    tree = dump()

    # Check for garbled email first
    fix_garbled_email(tree)

    # Tap email field, select-all + delete, then type clean email
    tap(540, 1921, 0.5)
    clear_field()
    adb('input', 'text', EVRI_EMAIL)
    time.sleep(0.5)
    # Press Enter to advance to password step
    adb('input', 'keyevent', '66')
    time.sleep(2.5)

    # Check if we hit "Something went wrong" or are on password screen
    tree = dump()
    ts = set(texts_all(tree))
    if 'Something went wrong' in ts:
        print("  [login] 'Something went wrong' — retrying", flush=True)
        # Tap back/retry and try again
        back(1.5)
        time.sleep(1.0)
        return do_login()

    # Fill password field (at y=714 in Welcome Back view)
    tap(540, 714, 0.5)
    clear_field()
    adb('input', 'text', EVRI_PASSWORD)
    time.sleep(0.5)
    # Press Enter to submit
    adb('input', 'keyevent', '66')
    time.sleep(5.0)
    tree = dump()
    ts = set(texts_all(tree))
    logged_in = 'Hey, Gavin!' in ts or 'Home' in ts or 'Features' in ts
    print(f"  {'[login] OK' if logged_in else '[login] May have failed'}", flush=True)
    return logged_in

def screen_state(tree):
    ts = set(texts_all(tree))
    if 'Email address *' in ts or 'Welcome back!' in ts or 'Something went wrong' in ts:
        return 'login'
    # Detect garbled email on Welcome screen (text contains @ but isn't the correct email)
    for t in ts:
        if '@' in t and 'gmail' in t.lower() and t != EVRI_EMAIL and 'Email' not in t:
            return 'login'
    if any(re.match(r'^\d+ manifest items$', t) for t in ts):
        return 'detail'
    # After selecting date, detail loads but count may not show yet
    if 'Detailed view' in ts and '596434' in ts or '598208' in ts:
        return 'detail_loading'
    if 'Manage Manifests' in ts and 'Round number' in ts:
        if any(re.match(r'^\d{2}/\d{2}/\d{4}', t) for t in ts):
            # Round AND date selected -> detail view
            return 'detail_loading'
        return 'manage_manifests'
    if 'Manage manifests' in ts and 'Add a parcel' in ts:
        return 'manifests_menu'   # The Manifests submenu list
    if 'Features' in ts or 'Your rounds and availability' in ts:
        return 'more_tab'         # More tab main menu
    if 'Training space' in ts or 'Hey, Gavin!' in ts or 'Training progress' in ts:
        return 'other_tab'
    if 'Services quality' in ts or 'Services Quality' in ts:
        return 'other_tab'
    return 'unknown'

# ── Navigation ────────────────────────────────────────────────────────────────
def go_to_manifests_menu():
    """
    Navigate to the Manifests menu (Manage manifests row visible).
    Confirmed nav: More tab (x=961) -> Manifests row (y=819) -> Manifests menu.
    """
    for _ in range(8):
        tree = dump()
        s = screen_state(tree)
        ts = set(texts_all(tree))

        if s == 'manifests_menu':
            return tree
        if s == 'login':
            do_login(); continue
        if s in ('detail', 'detail_loading'):
            back(1.2); continue
        if s == 'manage_manifests':
            back(1.2); continue
        # If we're anywhere with the More tab visible, use it
        if 'More' in ts:
            tap(961, 2228, 2.0)   # More tab x=961
            # Now tap Manifests row
            tree2 = dump()
            ts2 = set(texts_all(tree2))
            if 'Manifests' in ts2 and 'Your rounds and availability' in ts2:
                # Find Manifests row by text (coordinates may shift after app updates)
                tapped = False
                for el in tree2.iter():
                    t2 = el.get('text','').strip()
                    b2 = el.get('bounds','')
                    if t2 == 'Manifests' and b2:
                        nums = list(map(int, re.findall(r'\d+', b2)))
                        if len(nums)==4 and nums[3] > 400:  # not nav bar
                            cx = (nums[0]+nums[2])//2
                            cy = (nums[1]+nums[3])//2
                            tap(cx, cy, 2.5)
                            tapped = True
                            break
                if not tapped:
                    tap(480, 819, 2.5)  # fallback
            continue
        back(0.8)
    # Soft relaunch — NO force-stop (kills login session)
    adb('input','keyevent','KEYCODE_HOME')
    time.sleep(1.5)
    subprocess.run(['adb','shell','am','start','-n',
                    f'{EVRI_PKG}/.MainActivity'],
                   capture_output=True, timeout=12)
    time.sleep(5.0)
    for _ in range(6):
        tree = dump()
        s = screen_state(tree)
        ts = set(texts_all(tree))
        if s == 'manifests_menu': return tree
        if 'More' in ts:
            tap(961, 2228, 2.0)
            tree2 = dump()
            ts2b = set(texts_all(tree2))
            if 'Manifests' in ts2b:
                tapped2 = False
                for el in tree2.iter():
                    t2 = el.get('text','').strip()
                    b2 = el.get('bounds','')
                    if t2 == 'Manifests' and b2:
                        nums = list(map(int, re.findall(r'\d+', b2)))
                        if len(nums)==4 and nums[3] > 400:
                            tap((nums[0]+nums[2])//2, (nums[1]+nums[3])//2, 2.5)
                            tapped2 = True
                            break
                if not tapped2:
                    tap(480, 819, 2.5)
        else:
            back(0.8)
    return dump()

def go_to_manage_manifests():
    """Navigate to Manage Manifests form. Returns tree on Manage Manifests."""
    tree = go_to_manifests_menu()
    for _ in range(3):
        s = screen_state(tree)
        if s == 'manage_manifests':
            return tree
        if s == 'manifests_menu':
            # Find "Manage manifests" by text (post-update coords may differ)
            found = False
            for el in tree.iter():
                t2 = el.get('text','').strip()
                b2 = el.get('bounds','')
                if t2 == 'Manage manifests' and b2:
                    nums = list(map(int, re.findall(r'\d+', b2)))
                    if len(nums)==4:
                        tap((nums[0]+nums[2])//2, (nums[1]+nums[3])//2, 2.5)
                        found = True
                        break
            if not found:
                tap(540, 885, 2.5)  # fallback
            tree = dump()
        else:
            tree = go_to_manifests_menu()
    return tree

# ── Round & date discovery ─────────────────────────────────────────────────────
def discover_rounds():
    """Returns list of round IDs. Side effect: leaves app on Manifests menu."""
    tree = go_to_manage_manifests()
    # Open round picker — "Select" text at y=585-717 -> tap y=651
    tap(540, 651, 2.0)
    tree = dump()
    rounds = []
    for el in tree.iter():
        if el.get('class','').endswith('RadioButton') and el.get('clickable')=='true':
            t = el.get('text','').strip()
            if re.match(r'^\d{5,7}$', t) and t not in rounds:
                rounds.append(t)
    # Press back to dismiss without selecting
    back(1.2)
    return rounds

def get_dates_for_round(rn):
    """
    Navigate to Manage Manifests, select round, open manifest picker, read all dates.
    Returns (list_of_dmy_strings, iso_dates_sorted_desc).
    Side effect: leaves app on Manifests menu.
    """
    tree = go_to_manage_manifests()
    # Open round picker
    tap(540, 651, 2.0)
    tree = dump()

    # Find and tap the round's RadioButton
    rc = rb_by_partial(tree, rn)
    if not rc:
        back(1.0)
        return [], []
    tap(*rc, 2.0)
    tree = dump()

    # Confirm round selected and manifest Select now showing
    ts = texts_all(tree)
    if 'Select' not in ts or rn not in ts:
        back(1.2)
        return [], []

    # Open manifest picker — "Select" at y=843-975 -> tap y=909
    tap(540, 909, 2.0)
    tree = dump()

    # Read all date RadioButtons (all in DOM with real coordinates)
    all_dmy = []
    for el in tree.iter():
        if el.get('class','').endswith('RadioButton'):
            t = el.get('text','').strip()
            m = re.match(r'^(\d{2}/\d{2}/\d{4})', t)
            if m and m.group(1) not in all_dmy:
                all_dmy.append(m.group(1))

    # Close picker with back
    back(1.2)

    iso_dates = sorted([to_iso(d) for d in all_dmy], reverse=True)
    return all_dmy, iso_dates

# ── Scrape one manifest ───────────────────────────────────────────────────────
def scrape_one(rn, dmy):
    """
    Full scrape of one round+date.
    Navigates: Manifests menu -> Manage Manifests -> select round -> select date -> load detail.
    Returns list of parcel dicts. Side effect: leaves app on Manifests menu.
    """
    # Navigate to Manage Manifests
    tree = go_to_manage_manifests()

    # Select round
    tap(540, 651, 2.0)
    tree = dump()
    rc = rb_by_partial(tree, rn)
    if not rc:
        back(1.0)
        return []
    tap(*rc, 2.0)
    tree = dump()

    if rn not in texts_all(tree):
        back(1.2)
        return []

    # Open manifest picker
    tap(540, 909, 2.0)
    tree = dump()

    # Find and tap the target date — scroll up if it's off the bottom of the viewport
    found = False
    for attempt in range(14):
        dc = rb_by_partial(tree, dmy)
        if dc:
            tap(*dc, 3.5)
            found = True
            break
        # Check it exists in DOM at all
        if not any(dmy in el.get('text','') for el in tree.iter()
                   if el.get('class','').endswith('RadioButton')):
            break
        scroll_up_in_picker(600)
        tree = dump()

    if not found:
        back(1.0)
        return []

    # Wait for manifest to load and scroll through to collect all items
    tree = dump()
    last_texts = None
    scroll_attempts = 0
    max_scroll = 40
    all_positions = []  # list of text lists, one per scroll position

    def collect(txts):
        all_positions.append(list(txts))

    while scroll_attempts < max_scroll:
        current = texts_all(tree)
        collect(current)
        if current == last_texts:
            break
        last_texts = current
        scroll_down(400, 1400)
        tree = dump()
        # Second dump after brief pause to catch lazy-loaded type chips
        time.sleep(0.5)
        collect(texts_all(dump()))
        scroll_attempts += 1

    # Final dump to catch tail
    collect(texts_all(dump()))

    # Go back to Manifests menu
    back(1.5)

    iso = to_iso(dmy)

    # Parse each scroll position independently, merge results by barcode
    parcels_by_bc = OrderedDict()  # barcode -> parcel dict
    no_bc_parcels = []             # parcels without barcode (keep all)

    for pos_texts in all_positions:
        for p in parse(pos_texts, rn, iso):
            bc = p.get('barcode', '')
            if bc:
                existing = parcels_by_bc.get(bc)
                if existing is None:
                    parcels_by_bc[bc] = p
                else:
                    # Enrich existing record with any newly-found fields
                    if not existing.get('type') and p.get('type'):
                        existing['type'] = p['type']
                    if not existing.get('sender') and p.get('sender'):
                        existing['sender'] = p['sender']
            else:
                no_bc_parcels.append(p)

    return list(parcels_by_bc.values()) + no_bc_parcels



# ── Parse ─────────────────────────────────────────────────────────────────────
def to_iso(dmy):
    m = re.match(r'(\d{2})/(\d{2})/(\d{4})', dmy)
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else dmy

def parse(texts, rn, iso):
    # Strip UI chrome
    data = []
    for t in texts:
        if t in UI_SKIP: continue
        if re.match(r'^\d+ manifest items$', t): continue
        if re.match(r'^\d{5,7}$', t): continue
        if re.search(r'\d{2}/\d{2}/\d{4}', t): continue
        if re.match(r'^\d{13}$', t): continue   # manifest IDs
        data.append(t)

    # Parser handles BOTH formats:
    # Format A (CF/unable/delivered markers): STATUS -> address -> barcode -> type.sender
    # Format B (delivered items, no marker): address -> barcode -> type.sender
    parcels, i = [], 0
    while i < len(data):
        t = data[i]
        # Consume optional status marker
        status = ''
        if t in STATUS_SET:
            status = t
            i += 1
            if i >= len(data): break
            t = data[i]
        # t should now be an address line with a postcode
        m = PC_RE.search(t)
        if m:
            postcode = m.group(1).upper().replace('  ',' ')
            address  = t[:m.start()].strip().rstrip(',').strip()
            barcode = ptype = sender = flag = ''
            j = i + 1
            if j < len(data) and BARCODE_RE.match(data[j]): barcode = data[j]; j += 1
            if j < len(data) and '·' in data[j]:
                p = data[j].split('·',1); ptype,sender=p[0].strip(),p[1].strip(); j+=1
            if j < len(data) and data[j] in FLAGS: flag = data[j]; j += 1
            parcels.append({'round':rn,'date':iso,'status':status,
                            'address':address,'postcode':postcode,
                            'barcode':barcode,'type':ptype,'sender':sender,'flag':flag})
            i = j
        else:
            i += 1
    return parcels

# ── Upload + persist ──────────────────────────────────────────────────────────
def build_upload_text(parcels):
    """Build upload text for ALL parcels (including no-barcode ones for map/sender data)."""
    lines = []
    for p in parcels:
        addr = f"{p['address']}, {p['postcode']}"
        if p['barcode']:
            line = f"{addr} {p['barcode']} {p['type']} · {p['sender']}"
            if p['flag']: line += f" {p['flag']}"
        elif p['type'] or p['sender']:
            # No barcode but has type/sender — still useful for map stops
            line = f"{addr} {p['type']} · {p['sender']}"
        else:
            line = addr
        lines.append(line)
    return '\n'.join(lines)

def upload(rn, iso, parcels):
    text = build_upload_text(parcels)
    if not text: return {'ok': True, 'note': 'no barcoded parcels'}
    req = urllib.request.Request(
        f"{API_URL}?round={rn}&date={iso}",
        data=text.encode(), method='POST',
        headers={'X-Api-Key': API_KEY, 'Content-Type': 'text/plain'})
    try:
        ctx = ssl._create_unverified_context() if DASHBOARD_URL.startswith('https://localhost') else None
        resp = urllib.request.urlopen(req, context=ctx, timeout=20)
        return json.loads(resp.read())
    except Exception as e:
        return {'ok': False, 'error': str(e)}

def build_prefix_map():
    """Build barcode-prefix -> dominant-type map from barcode_index (>=80% confidence, n>=3)."""
    bc_path = EVRI_DIR / 'barcode_index.json'
    try: bc_index = json.loads(bc_path.read_text())
    except: return {}, {}
    prefix_types = defaultdict(Counter)
    for bc, info in bc_index.items():
        t = info.get('type', '')
        if t and len(bc) >= 6:
            prefix_types[bc[:6]][t] += 1
    prefix_map = {}
    for pref, types in prefix_types.items():
        total = sum(types.values())
        top_type, top_count = types.most_common(1)[0]
        if total >= 3 and top_count / total >= 0.80:
            prefix_map[pref] = top_type
    return bc_index, prefix_map

def enrich_types(parcels):
    """Fill missing type/sender from barcode_index or prefix map."""
    bc_index, prefix_map = build_prefix_map()
    enriched = 0
    for p in parcels:
        if p.get('type'):
            continue
        bc = p.get('barcode', '')
        if not bc:
            continue
        # 1. Try exact barcode match in index
        if bc in bc_index:
            p['type'] = bc_index[bc].get('type', '')
            if not p.get('sender'):
                p['sender'] = bc_index[bc].get('sender', '')
            enriched += 1
        # 2. Try prefix map
        elif len(bc) >= 6 and bc[:6] in prefix_map:
            p['type'] = prefix_map[bc[:6]]
            enriched += 1
    return parcels, enriched

def _get_rate(round_id, parcel_type, rates_cache=[None]):
    """Get per-parcel rate. Caches rates.json on first call."""
    if rates_cache[0] is None:
        try:
            rates_cache[0] = json.loads((EVRI_DIR / 'rates.json').read_text()).get('rounds', {})
        except:
            rates_cache[0] = {}
    r = rates_cache[0].get(str(round_id), {})
    key = parcel_type.lower().replace(' ','_').replace('/','_').replace('-','_')
    # Try direct key, then plural alias (collection -> collections), then parcels fallback
    if key in r:
        return r[key]
    plural = key + 's'
    if plural in r:
        return r[plural]
    return r.get('parcels', 0.0)

def sync_to_db(parcels, rn, iso):
    """Push parcels + auto-calculated earnings to SQLite so dashboard updates immediately."""
    try:
        import sqlite3
        db_path = EVRI_DIR / 'evri.db'
        if not db_path.exists(): return
        db = sqlite3.connect(str(db_path))

        # Upsert parcels
        for x in parcels:
            db.execute("""
                INSERT OR REPLACE INTO parcels
                  (date, round, barcode, type, sender, address, postcode, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (iso, str(rn), x.get('barcode',''), x.get('type',''),
                  x.get('sender',''), x.get('address',''),
                  x.get('postcode',''), x.get('status','')))

        # Auto-calculate and upsert estimated earnings (only if no manually-verified entry)
        from datetime import datetime as _dt
        pay_period = 'P1' if _dt.strptime(iso, '%Y-%m-%d') >= _dt(2026, 2, 22) else 'P12'
        manifest, total = {}, 0.0
        for x in parcels:
            t = x.get('type', '')
            if not t: continue
            manifest[t] = manifest.get(t, 0) + 1
            total += _get_rate(rn, t)
        total = round(total, 2)
        db.execute("""
            INSERT OR REPLACE INTO earnings (date, round, pay_period, total, manifest, notes)
            SELECT ?, ?, ?, ?, ?, ?
            WHERE NOT EXISTS (
                SELECT 1 FROM earnings WHERE date=? AND round=?
                AND (notes IS NULL OR notes NOT LIKE 'auto%')
            )
        """, (iso, str(rn), pay_period, total, json.dumps(manifest),
              'auto-calculated from manifest', iso, str(rn)))
        # Always update auto entries with latest data
        db.execute("""
            UPDATE earnings SET total=?, manifest=?, pay_period=?
            WHERE date=? AND round=? AND (notes LIKE 'auto%' OR notes IS NULL)
        """, (total, json.dumps(manifest), pay_period, iso, str(rn)))

        db.commit()
        db.close()
    except Exception as e:
        print(f"  [db sync error: {e}]", flush=True)

def save_parcels(parcels, rn, iso):
    # Per-date scraped file
    p = EVRI_DIR / f'scraped_{iso}.json'
    existing = []
    try: existing = json.loads(p.read_text())
    except: pass
    other = [e for e in existing if str(e.get('round','')) != str(rn)]
    this  = [{'round':rn,'date':iso,'barcode':x['barcode'],'type':x['type'],
               'sender':x['sender'],'address':x['address'],'postcode':x.get('postcode',''),
               'status':x.get('status','')}
             for x in parcels]
    p.write_text(json.dumps(other+this))
    # Sync to SQLite immediately
    sync_to_db(this, rn, iso)
    # Barcode index
    bc_path = EVRI_DIR / 'barcode_index.json'
    bc = {}
    try: bc = json.loads(bc_path.read_text())
    except: pass
    added = 0
    for x in this:
        if x['barcode'] and x['barcode'] not in bc and x['sender']:
            bc[x['barcode']] = {'sender':x['sender'],'type':x['type'],
                                  'date':iso,'round':rn}
            added += 1
    if added: bc_path.write_text(json.dumps(bc))
    return added

# ── Results store ─────────────────────────────────────────────────────────────
def load_results():
    r = {}
    if RESULTS_FILE.exists():
        for line in RESULTS_FILE.read_text().splitlines():
            try: e=json.loads(line); r[f"{e['round']}|{e['date']}"]=e
            except: pass
    return r

def save_result(results, e):
    results[f"{e['round']}|{e['date']}"] = e
    RESULTS_FILE.write_text('\n'.join(json.dumps(x) for x in results.values())+'\n')

# ── n8n webhook notification ─────────────────────────────────────────────────
def notify_webhook(message, ok_count=0, err_count=0, bc_total=0, elapsed=0):
    """Post completion notification to n8n webhook."""
    if not N8N_WEBHOOK_URL:
        return
    payload = json.dumps({
        'status': 'success' if err_count == 0 else 'partial',
        'message': message,
        'uploaded': ok_count,
        'errors': err_count,
        'barcode_index_size': bc_total,
        'elapsed_minutes': round(elapsed / 60, 1),
    })
    req = urllib.request.Request(
        N8N_WEBHOOK_URL, data=payload.encode(), method='POST',
        headers={'Content-Type': 'application/json', 'User-Agent': 'evri-scraper/1.0'})
    try:
        ctx = ssl._create_unverified_context() if N8N_WEBHOOK_URL.startswith('https://n8n.') else None
        urllib.request.urlopen(req, timeout=10, context=ctx)
    except Exception as e:
        print(f"  [webhook error: {e}]", flush=True)

# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--round', help='Only this round')
    ap.add_argument('--date', help='Only this date (YYYY-MM-DD, "today", or "yesterday")')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--force', action='store_true', help='Re-scrape even if already done')
    args = ap.parse_args()

    # Resolve "today" / "yesterday" date aliases
    if args.date == 'today':
        from datetime import date as _date
        args.date = _date.today().strftime('%Y-%m-%d')
    elif args.date == 'yesterday':
        from datetime import date as _date, timedelta as _td
        args.date = (_date.today() - _td(days=1)).strftime('%Y-%m-%d')

    print("[scraper] Discovering rounds...", flush=True)
    all_rounds = [r for r in discover_rounds() if r not in SKIP_ROUNDS]
    if args.round: all_rounds = [r for r in all_rounds if r == args.round]
    print(f"Rounds: {all_rounds}\n", flush=True)

    results = load_results()
    schedule = {}  # rn -> [iso_dates]

    for rn in all_rounds:
        _, iso_dates = get_dates_for_round(rn)
        if args.date: iso_dates = [d for d in iso_dates if d == args.date]
        remaining = iso_dates if args.force else [d for d in iso_dates if not results.get(f"{rn}|{d}",{}).get('ok')]
        schedule[rn] = (iso_dates, remaining)
        print(f"  Round {rn}: {len(iso_dates)} dates, {len(remaining)} to scrape", flush=True)

    total = sum(len(r) for _,r in schedule.values())
    print(f"\n[scraper] {total} manifests to capture\n", flush=True)

    if args.dry_run:
        for rn,(all_d,rem) in schedule.items():
            print(f"Round {rn} -- {len(rem)} remaining:")
            for d in rem: print(f"  {d}")
        return

    grand_ok = grand_err = 0
    t_total = time.time()

    for rn, (all_d, remaining) in schedule.items():
        if not remaining:
            print(f"Round {rn}: all done", flush=True); continue
        print(f"\n-- Round {rn} ({len(remaining)} manifests) --", flush=True)

        for iso in remaining:
            y,mo,d = iso.split('-')
            dmy = f"{d}/{mo}/{y}"
            t1 = time.time()

            parcels = scrape_one(rn, dmy)
            if not parcels:
                print(f"  FAIL {iso} -- parse empty [{time.time()-t1:.0f}s]", flush=True)
                save_result(results, {'round':rn,'date':iso,'ok':False,'reason':'empty'})
                grand_err += 1; continue

            parcels, enriched = enrich_types(parcels)
            result = upload(rn, iso, parcels)
            bc_added = save_parcels(parcels, rn, iso)
            elapsed = time.time()-t1
            types = Counter(p['type'] for p in parcels if p['type'])
            still_unknown = sum(1 for p in parcels if not p['type'])
            ok = result.get('ok', False)
            unk_str = f" +{still_unknown}unk" if still_unknown else ""
            enr_str = f" ~{enriched}enr" if enriched else ""
            print(f"  {'OK' if ok else 'ERR'} {iso} -- {len(parcels)}p {dict(types)}{unk_str}{enr_str} +{bc_added}bc [{elapsed:.0f}s]",
                  flush=True)
            save_result(results, {**result,'round':rn,'date':iso,'parsed':len(parcels)})
            grand_ok += 1 if ok else 0
            if not ok: grand_err += 1

    elapsed_total = time.time()-t_total
    bc_total = 0
    try: bc_total = len(json.loads((EVRI_DIR/'barcode_index.json').read_text()))
    except: pass

    msg = (f"Manifest scrape complete in {elapsed_total/60:.1f} min\n"
           f"{grand_ok} uploaded, {grand_err} errors\n"
           f"Barcode index: {bc_total} entries")
    print(f"\n{'='*52}\n{msg}", flush=True)

    # Auto-sync earnings_log.json with new scraped dates
    try:
        sync_earnings_log()
    except Exception as e:
        print(f"  [earnings sync error: {e}]", flush=True)

    # Build detailed earnings message for Discord
    earnings_msg = msg
    try:
        log = json.loads((EVRI_DIR / 'earnings_log.json').read_text())
        # Find entries for the dates we just scraped
        scraped_dates = set()
        for rn, results in all_results.items() if 'all_results' in dir() else []:
            for r in results:
                scraped_dates.add(r.get('date'))

        # If no specific dates were tracked, show today's entries
        if not scraped_dates:
            from datetime import date
            scraped_dates.add(date.today().strftime('%Y-%m-%d'))

        recent = [e for e in log.get('entries', [])
                  if e.get('date') in scraped_dates]
        if not recent:
            recent = log.get('entries', [])[-2:]
        lines = []
        day_totals = {}
        for e in recent:
            d = e.get('date', '?')
            t = e.get('total', 0)
            r = e.get('round', '?')
            m = e.get('manifest', {})
            parcel_count = sum(m.values()) if isinstance(m, dict) else 0
            lines.append(f"R{r}: £{t:.2f} ({parcel_count}p)")
            day_totals[d] = day_totals.get(d, 0) + t
        for d, dt in day_totals.items():
            lines.insert(0, f"**{d}** — £{dt:.2f}")
        lines.append(f"Running total: **£{log.get('running_total', 0):.2f}**")

        # Drop analysis — load scraped parcels for today's dates
        drop_lines = []
        for d in day_totals:
            scraped_path = EVRI_DIR / f'scraped_{d}.json'
            if not scraped_path.exists():
                continue
            parcels = json.loads(scraped_path.read_text())
            by_addr = defaultdict(list)
            for p in parcels:
                addr = (p.get('address') or '').strip()
                pc = (p.get('postcode') or '').strip()
                if addr or pc:
                    key = (addr.lower(), pc.upper())
                    by_addr[key].append(p)
            total_parcels = len(parcels)
            unique_stops = len(by_addr)
            multi_drops = {k: pkgs for k, pkgs in by_addr.items() if len(pkgs) >= 2}
            multi_parcel_count = sum(len(pkgs) for pkgs in multi_drops.values())

            drop_lines.append(f"\n🗺️ **Drop analysis ({d})**")
            drop_lines.append(f"{total_parcels} parcels → {unique_stops} stops "
                              f"({total_parcels/unique_stops:.1f} avg/stop)")
            drop_lines.append(f"Multi-drops: {len(multi_drops)} stops, "
                              f"{multi_parcel_count} parcels ({multi_parcel_count*100//total_parcels}%)")
            # Top 5 multi-drops (by address)
            top = sorted(multi_drops.items(), key=lambda x: -len(x[1]))[:5]
            if top:
                drop_lines.append("Top drops:")
                for (_, _), pkgs in top:
                    sample = pkgs[0]
                    full = (sample.get('address') or '').strip()
                    first_line = full.split(',')[0].strip() if full else sample.get('postcode', '')
                    drop_lines.append(f"  • {first_line} ×{len(pkgs)}")

        if drop_lines:
            lines.extend(drop_lines)

        earnings_msg = '\n'.join(lines)
    except Exception:
        pass

    # Print detailed analysis to console for immediate viewing
    if earnings_msg.strip() and earnings_msg != msg:
        print(f"\n🔍 **Evri Scrape Complete**", flush=True)
        # Clean up markdown formatting for console
        console_msg = earnings_msg.replace('**', '').replace('🗺️ ', '🗺️ ')
        print(console_msg, flush=True)
        print(f" ⏱️ {elapsed_total/60:.1f} min | {grand_ok} uploaded, {grand_err} errors", flush=True)

    # Post to n8n webhook
    notify_webhook(earnings_msg, grand_ok, grand_err, bc_total, elapsed_total)

def sync_earnings_log():
    """Sync new scraped dates into earnings_log.json without overwriting existing entries."""
    log_path = EVRI_DIR / 'earnings_log.json'
    try:
        log = json.loads(log_path.read_text())
    except:
        log = {'entries': [], 'running_total': 0, 'period_totals': {}, 'last_updated': None}

    existing = set((e.get('date'), str(e.get('round',''))) for e in log.get('entries', []))
    rates = {}
    try:
        rates = json.loads((EVRI_DIR / 'rates.json').read_text()).get('rounds', {})
    except: pass

    added = 0
    date_str = None
    for f in sorted(EVRI_DIR.glob('scraped_2026-*.json')):
        date_str = f.stem.replace('scraped_', '')
        try:
            parcels = json.loads(f.read_text())
        except: continue

        by_round = defaultdict(list)
        for p in parcels:
            by_round[p['round']].append(p)

        for rn, ps in by_round.items():
            if (date_str, str(rn)) in existing:
                continue  # don't overwrite
            r = rates.get(str(rn), {})
            manifest, total = {}, 0.0
            for p in ps:
                t = p.get('type','')
                if not t: continue
                manifest[t] = manifest.get(t, 0) + 1
                key = t.lower().replace(' ','_').replace('/','_').replace('-','_')
                rate = r.get(key, r.get(key+'s', r.get('parcels', 0.0)))
                total += rate
            total = round(total, 2)
            pay_period = 'P1' if date_str >= '2026-02-22' else 'P12'
            log['entries'].append({
                'date': date_str, 'round': rn, 'pay_period': pay_period,
                'manifest': manifest, 'total': total,
                'notes': 'auto-calculated from manifest'
            })
            existing.add((date_str, str(rn)))
            added += 1

    if added:
        log['entries'].sort(key=lambda e: (e.get('date',''), str(e.get('round',''))))
        log['running_total'] = round(sum(e.get('total',0) for e in log['entries']), 2)
        log['last_updated'] = date_str
        log_path.write_text(json.dumps(log, indent=2))
        print(f"  [earnings_log: +{added} new entries, total GBP{log['running_total']:.2f}]", flush=True)

if __name__ == '__main__':
    main()
