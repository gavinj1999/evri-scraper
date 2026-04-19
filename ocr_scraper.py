#!/usr/bin/env python3
"""
Evri OCR Scraper — Coordinate-free manifest scraper using screenshot + OCR.

Instead of tapping hardcoded screen coordinates (which break when the app updates),
this finds elements by their visible TEXT using Tesseract OCR on screenshots.

Reuses all parsing, upload, DB sync, and notification logic from auto_scrape_all.py.
"""
import subprocess, time, re, json, sys, argparse, os
from pathlib import Path
from PIL import Image
import pytesseract

# Import shared logic from the original scraper
EVRI_DIR = Path(__file__).parent
sys.path.insert(0, str(EVRI_DIR))
from auto_scrape_all import (
    load_env, to_iso, parse, upload, save_parcels, load_results, save_result,
    notify_webhook, sync_earnings_log, enrich_types, build_prefix_map,
    EVRI_PKG, SKIP_ROUNDS, UI_SKIP, BARCODE_RE, STATUS_SET, FLAGS, PC_RE,
)

load_env()

EVRI_EMAIL = os.environ.get('EVRI_EMAIL', '')
EVRI_PASSWORD = os.environ.get('EVRI_PASSWORD', '')
SCREENSHOT_PATH = '/tmp/evri_ocr.png'

# ── OCR primitives ───────────────────────────────────────────────────────────

def screenshot():
    """Capture phone screen and return PIL Image."""
    with open(SCREENSHOT_PATH, 'wb') as f:
        subprocess.run(['adb', 'exec-out', 'screencap', '-p'], stdout=f, timeout=10)
    return Image.open(SCREENSHOT_PATH)


def ocr(img=None):
    """Run OCR on screenshot, return list of {text, cx, cy, conf} dicts."""
    if img is None:
        img = screenshot()
    data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
    results = []
    for i, text in enumerate(data['text']):
        t = text.strip()
        if t and data['conf'][i] >= 30:
            x, y, w, h = data['left'][i], data['top'][i], data['width'][i], data['height'][i]
            results.append({'text': t, 'cx': x + w // 2, 'cy': y + h // 2,
                            'x': x, 'y': y, 'w': w, 'h': h, 'conf': data['conf'][i]})
    return results


def fix_ocr_postcode(line):
    """Fix common OCR errors in UK postcodes: O→0, l→1 in digit positions."""
    # UK postcode pattern: A1A 1AA or A11 1AA etc.
    # The second half always starts with a digit: fix O→0 there
    def fix_match(m):
        prefix = m.group(1)
        digit_pos = m.group(2)  # Should be a digit but OCR might read O as letter
        suffix = m.group(3)
        # Fix common OCR digit/letter confusion
        digit_pos = digit_pos.replace('O', '0').replace('o', '0').replace('l', '1').replace('I', '1')
        return f"{prefix}{digit_pos}{suffix}"
    # Match the second half of a UK postcode: space + (digit)(two letters) at end of string
    line = re.sub(r'(\b[A-Z]{1,2}\d[\dA-Z]?\s+)([O0Il1]\d?)([A-Z]{2})\b', fix_match, line, flags=re.I)
    # Also fix standalone postcode second half
    line = re.sub(r'(\s)([Oo])([A-Z]{2})(\s|,|$)', lambda m: f"{m.group(1)}0{m.group(3)}{m.group(4)}", line)
    return line


def ocr_lines(img=None):
    """Run OCR and group words into full lines. Returns list of line strings."""
    if img is None:
        img = screenshot()
    data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
    lines = {}
    for i, text in enumerate(data['text']):
        t = text.strip()
        if not t or data['conf'][i] < 30:
            continue
        key = (data['block_num'][i], data['par_num'][i], data['line_num'][i])
        if key not in lines:
            lines[key] = []
        lines[key].append(t)
    # Join words into full lines, fix OCR quirks
    result = []
    for key in sorted(lines.keys()):
        line = ' '.join(lines[key])
        # OCR reads · as - or -- ; normalize to ·
        line = re.sub(r'\s*-\s*-\s*', ' · ', line)
        line = re.sub(r'\s+-\s+', ' · ', line)
        # Fix postcode OCR errors (O→0, l→1)
        line = fix_ocr_postcode(line)
        if len(line) > 1:
            result.append(line)
    return result


def find_text(target, items=None, min_conf=40):
    """Find text on screen. Returns (cx, cy) or None."""
    if items is None:
        items = ocr()
    # Exact match first
    for item in items:
        if item['text'].lower() == target.lower() and item['conf'] >= min_conf:
            return item['cx'], item['cy']
    # Partial match
    for item in items:
        if target.lower() in item['text'].lower() and item['conf'] >= min_conf:
            return item['cx'], item['cy']
    return None


def find_all_matching(pattern, items=None, min_conf=40):
    """Find all text items matching a regex pattern. Returns list of (text, cx, cy)."""
    if items is None:
        items = ocr()
    results = []
    for item in items:
        if re.match(pattern, item['text']) and item['conf'] >= min_conf:
            results.append((item['text'], item['cx'], item['cy']))
    return results


def screen_has(target, items=None):
    """Check if text appears on screen."""
    return find_text(target, items) is not None


def tap(x, y, wait=2.0):
    """Tap screen coordinates."""
    subprocess.run(['adb', 'shell', 'input', 'tap', str(x), str(y)],
                   capture_output=True, timeout=10)
    time.sleep(wait)


def tap_text(target, wait=2.0, items=None):
    """Find text on screen and tap it. Returns True if found."""
    pos = find_text(target, items)
    if pos:
        tap(*pos, wait)
        return True
    return False


def tap_below(label, offset=120, wait=2.0, items=None):
    """Find a label and tap below it (for dropdowns whose value text is unreadable)."""
    pos = find_text(label, items)
    if pos:
        tap(pos[0], pos[1] + offset, wait)
        return True
    return False


def back(wait=1.0):
    """Press back key."""
    subprocess.run(['adb', 'shell', 'input', 'keyevent', 'KEYCODE_BACK'],
                   capture_output=True, timeout=10)
    time.sleep(wait)


def scroll_down(amount=400, y_start=1400):
    """Scroll down."""
    subprocess.run(['adb', 'shell', 'input', 'swipe', '540', str(y_start),
                    '540', str(y_start - amount), '400'],
                   capture_output=True, timeout=10)
    time.sleep(1.0)


def wait_for_text(target, timeout=15):
    """Wait until text appears on screen."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if screen_has(target):
            return True
        time.sleep(1.5)
    return False


# ── Navigation ───────────────────────────────────────────────────────────────

def do_login():
    """Handle login if needed."""
    items = ocr()
    if screen_has('Welcome', items) and screen_has('back!', items):
        # Password page — enter password
        pos = find_text('Password', items)
        if pos:
            tap(pos[0], pos[1] + 80, 1)  # Tap the password field
            time.sleep(0.5)
            subprocess.run(['adb', 'shell', 'input', 'text', EVRI_PASSWORD],
                           capture_output=True, timeout=10)
            back(0.5)  # Dismiss keyboard
            # Tap Login button (at bottom, white-on-blue so OCR can't read it)
            tap(540, 2200, 8)
            return True

    if screen_has('Email', items) or screen_has('Get', items):
        # Email page — email should be pre-filled, tap Get started
        tap(540, 2200, 3)
        time.sleep(2)
        return do_login()  # Recurse to handle password page

    return False


def ensure_app_running():
    """Make sure Evri app is in foreground and logged in."""
    subprocess.run(['adb', 'shell', 'am', 'start', '-n',
                    f'{EVRI_PKG}/.MainActivity'],
                   capture_output=True, timeout=10)
    time.sleep(3)

    items = ocr()
    if screen_has('Welcome', items) or screen_has('Email', items):
        do_login()
        items = ocr()

    return items


def go_to_manage_manifests():
    """Navigate to the Manage Manifests screen. Returns True on success."""
    for attempt in range(8):
        items = ocr()
        visible = [item['text'] for item in items if item['conf'] >= 50 and len(item['text']) > 2]
        print(f"  [nav] attempt {attempt+1}, screen: {visible[:6]}", flush=True)

        # Already on Manage Manifests?
        if screen_has('Round', items) and screen_has('number', items):
            print("  [nav] On Manage Manifests", flush=True)
            return True

        # On Manifests menu? (has "Manage manifests" as a menu item AND "parcel" in descriptions)
        if screen_has('Manage', items) and screen_has('manifests', items) and screen_has('parcel', items):
            print("  [nav] On Manifests menu, tapping Manage...", flush=True)
            tap_text('Manage', 4, items)
            continue

        # On More tab menu? (has "Manifests" as a menu item AND "rounds" in descriptions)
        if screen_has('Manifests', items) and screen_has('availability', items):
            print("  [nav] On More tab, tapping Manifests...", flush=True)
            tap_text('Manifests', 4, items)
            continue

        # On home or other tab? Tap More in bottom nav
        if screen_has('More', items):
            print("  [nav] Tapping More tab...", flush=True)
            tap_text('More', 4, items)
            continue

        # Unknown state — try back
        print("  [nav] Unknown state, pressing back", flush=True)
        back(2)

    # Final check
    items = ocr()
    return screen_has('Round', items) and screen_has('number', items)


# ── Round & date discovery ───────────────────────────────────────────────────

def discover_rounds():
    """Open round picker, read round numbers, dismiss. Returns list of round IDs."""
    if not go_to_manage_manifests():
        print("[discover_rounds] Failed to reach Manage Manifests")
        return []

    # Small delay for page to stabilize after navigation
    time.sleep(1.5)

    # Open round picker by tapping below "Round number"
    if not tap_below('number', 120, 3):
        # Retry once — OCR can be inconsistent
        time.sleep(2)
        if not tap_below('number', 120, 3):
            items = ocr()
            visible = [item['text'] for item in items if item['conf'] >= 40 and len(item['text']) > 2]
            print(f"[discover_rounds] Could not find 'number' label. Screen: {visible[:8]}")
            return []

    # Read round numbers from picker
    items = ocr()
    rounds = []
    for item in items:
        if re.match(r'^\d{5,7}$', item['text']) and item['conf'] >= 50:
            if item['text'] not in rounds:
                rounds.append(item['text'])

    # Dismiss picker
    back(1.5)
    return rounds


def get_dates_for_round(rn):
    """Select a round, open manifest picker, read all dates.
    Returns (list_of_dmy_strings, iso_dates_sorted_desc)."""
    if not go_to_manage_manifests():
        return [], []

    # Open round picker
    if not tap_below('number', 120, 3):
        return [], []

    # Check what's in the picker
    items = ocr()
    picker_texts = [item['text'] for item in items if item['conf'] >= 40]
    print(f"  [get_dates] Picker contents: {picker_texts[:10]}", flush=True)

    # Tap the target round
    if not tap_text(rn, 3):
        print(f"  [get_dates] Round {rn} not found in picker (available: {[t for t in picker_texts if re.match(r'^\\d{5,7}$', t)]})", flush=True)
        back(1)
        return [], []

    # Wait for round to be selected and form to update
    items = ocr()

    # Open manifest picker — tap below "Manifest" label
    if not tap_below('Manifest', 120, 3, items):
        # Manifest label might not be visible yet, wait and retry
        time.sleep(2)
        if not tap_below('Manifest', 120, 3):
            back(1)
            return [], []

    # Read all date entries from the manifest picker
    items = ocr()
    all_dmy = []
    for item in items:
        m = re.match(r'^(\d{2}/\d{2}/\d{4})', item['text'])
        if m and m.group(1) not in all_dmy:
            all_dmy.append(m.group(1))

    # Dismiss picker
    back(1.2)

    iso_dates = sorted([to_iso(d) for d in all_dmy], reverse=True)
    return all_dmy, iso_dates


# ── Scrape one manifest ─────────────────────────────────────────────────────

def scrape_one(rn, dmy):
    """Full scrape of one round+date. Returns list of parcel dicts."""
    if not go_to_manage_manifests():
        return []

    # Select round
    print(f"  [scrape] Opening round picker...", flush=True)
    if not tap_below('number', 120, 3):
        print(f"  [scrape] FAIL: couldn't find 'number' label", flush=True)
        return []
    print(f"  [scrape] Selecting round {rn}...", flush=True)
    if not tap_text(rn, 3):
        print(f"  [scrape] FAIL: round {rn} not in picker", flush=True)
        back(1)
        return []

    # Select date
    print(f"  [scrape] Opening manifest picker...", flush=True)
    if not tap_below('Manifest', 120, 3):
        print(f"  [scrape] FAIL: couldn't find 'Manifest' label", flush=True)
        return []
    print(f"  [scrape] Selecting date {dmy}...", flush=True)

    # Find and tap the target date — may need to scroll in picker
    found = False
    for attempt in range(10):
        if tap_text(dmy, 4):
            found = True
            break
        # Scroll down in picker to find older dates
        scroll_down(600, 1600)

    if not found:
        print(f"  [scrape] FAIL: date {dmy} not found in picker", flush=True)
        back(1)
        return []
    print(f"  [scrape] Date selected, waiting for detail view...", flush=True)

    # Wait for manifest detail to load
    time.sleep(3)

    # Check we're on the detail view
    first_lines = ocr_lines()
    print(f"  [scrape] Detail view first lines: {first_lines[8:12]}", flush=True)

    # Collect all text from the detail view by scrolling
    # Use ocr_lines() to get properly grouped lines (not individual words)
    all_positions = []
    last_key_lines = None
    for scroll_attempt in range(40):
        current = ocr_lines()
        all_positions.append(current)

        # Compare only parcel-relevant lines (skip header/timestamp which changes)
        key_lines = [l for l in current if re.match(r'^[A-Z]{2}', l) or '·' in l or 'manifest items' in l]
        if key_lines == last_key_lines and scroll_attempt > 0:
            break
        last_key_lines = key_lines
        scroll_down(400, 1400)
        # Second capture after brief pause for lazy-loaded type chips
        time.sleep(0.5)
        all_positions.append(ocr_lines())

    # Final capture
    all_positions.append(ocr_lines())
    print(f"  [scrape] Captured {len(all_positions)} scroll positions, {scroll_attempt+1} scrolls", flush=True)

    # Go back
    back(1.5)

    # Parse each scroll position
    iso = to_iso(dmy)
    from collections import OrderedDict
    parcels_by_bc = OrderedDict()
    no_bc_parcels = []

    for pos_texts in all_positions:
        for p in parse(pos_texts, rn, iso):
            bc = p.get('barcode', '')
            if bc:
                existing = parcels_by_bc.get(bc)
                if existing is None:
                    parcels_by_bc[bc] = p
                else:
                    if not existing.get('type') and p.get('type'):
                        existing['type'] = p['type']
                    if not existing.get('sender') and p.get('sender'):
                        existing['sender'] = p['sender']
            else:
                no_bc_parcels.append(p)

    return list(parcels_by_bc.values()) + no_bc_parcels


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--round', help='Only this round')
    ap.add_argument('--date', help='Only this date (YYYY-MM-DD, "today", or "yesterday")')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--force', action='store_true', help='Re-scrape even if already done')
    args = ap.parse_args()

    if args.date == 'today':
        from datetime import date as _date
        args.date = _date.today().strftime('%Y-%m-%d')
    elif args.date == 'yesterday':
        from datetime import date as _date, timedelta as _td
        args.date = (_date.today() - _td(days=1)).strftime('%Y-%m-%d')

    ensure_app_running()

    print("[scraper] Discovering rounds...", flush=True)
    all_rounds = [r for r in discover_rounds() if r not in SKIP_ROUNDS]
    if args.round:
        all_rounds = [r for r in all_rounds if r == args.round]
    print(f"Rounds: {all_rounds}\n", flush=True)

    results = load_results()
    schedule = {}

    for rn in all_rounds:
        _, iso_dates = get_dates_for_round(rn)
        if args.date:
            iso_dates = [d for d in iso_dates if d == args.date]
        remaining = iso_dates if args.force else [
            d for d in iso_dates if not results.get(f"{rn}|{d}", {}).get('ok')]
        schedule[rn] = (iso_dates, remaining)
        print(f"  Round {rn}: {len(iso_dates)} dates, {len(remaining)} to scrape", flush=True)

    total = sum(len(r) for _, r in schedule.values())
    print(f"\n[scraper] {total} manifests to capture\n", flush=True)

    if args.dry_run:
        for rn, (all_d, rem) in schedule.items():
            print(f"Round {rn} -- {len(rem)} remaining:")
            for d in rem:
                print(f"  {d}")
        return

    grand_ok = grand_err = 0
    t_total = time.time()

    for rn, (all_d, remaining) in schedule.items():
        if not remaining:
            print(f"Round {rn}: all done", flush=True)
            continue
        print(f"\n-- Round {rn} ({len(remaining)} manifests) --", flush=True)

        for iso in remaining:
            y, mo, d = iso.split('-')
            dmy = f"{d}/{mo}/{y}"
            t1 = time.time()

            parcels = scrape_one(rn, dmy)
            if not parcels:
                print(f"  FAIL {iso} -- parse empty [{time.time()-t1:.0f}s]", flush=True)
                save_result(results, {'round': rn, 'date': iso, 'ok': False, 'reason': 'empty'})
                grand_err += 1
                continue

            from collections import Counter
            parcels, enriched = enrich_types(parcels)
            result = upload(rn, iso, parcels)
            bc_added = save_parcels(parcels, rn, iso)
            elapsed = time.time() - t1
            types = Counter(p['type'] for p in parcels if p['type'])
            still_unknown = sum(1 for p in parcels if not p['type'])
            ok = result.get('ok', False)
            unk_str = f" +{still_unknown}unk" if still_unknown else ""
            enr_str = f" ~{enriched}enr" if enriched else ""
            print(f"  {'OK' if ok else 'ERR'} {iso} -- {len(parcels)}p {dict(types)}"
                  f"{unk_str}{enr_str} +{bc_added}bc [{elapsed:.0f}s]", flush=True)
            save_result(results, {**result, 'round': rn, 'date': iso, 'parsed': len(parcels)})
            grand_ok += 1 if ok else 0
            if not ok:
                grand_err += 1

    elapsed_total = time.time() - t_total
    bc_total = 0
    try:
        bc_total = len(json.loads((EVRI_DIR / 'barcode_index.json').read_text()))
    except:
        pass

    msg = (f"Manifest scrape complete in {elapsed_total/60:.1f} min\n"
           f"{grand_ok} uploaded, {grand_err} errors\n"
           f"Barcode index: {bc_total} entries")
    print(f"\n{'='*52}\n{msg}", flush=True)

    try:
        sync_earnings_log()
    except Exception as e:
        print(f"  [earnings sync error: {e}]", flush=True)

    # Build earnings message (same logic as original)
    earnings_msg = msg
    try:
        from collections import defaultdict
        log = json.loads((EVRI_DIR / 'earnings_log.json').read_text())
        scraped_dates = set()
        if not scraped_dates:
            from datetime import date
            scraped_dates.add(date.today().strftime('%Y-%m-%d'))
        recent = [e for e in log.get('entries', []) if e.get('date') in scraped_dates]
        if not recent:
            recent = log.get('entries', [])[-2:]
        lines = []
        day_totals = {}
        for e in recent:
            d, t, r = e.get('date', '?'), e.get('total', 0), e.get('round', '?')
            m = e.get('manifest', {})
            parcel_count = sum(m.values()) if isinstance(m, dict) else 0
            lines.append(f"R{r}: £{t:.2f} ({parcel_count}p)")
            day_totals[d] = day_totals.get(d, 0) + t
        for d, dt in day_totals.items():
            lines.insert(0, f"**{d}** — £{dt:.2f}")
        lines.append(f"Running total: **£{log.get('running_total', 0):.2f}**")

        # Drop analysis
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
                    by_addr[(addr.lower(), pc.upper())].append(p)
            total_parcels = len(parcels)
            unique_stops = len(by_addr) or 1
            multi_drops = {k: pkgs for k, pkgs in by_addr.items() if len(pkgs) >= 2}
            multi_parcel_count = sum(len(pkgs) for pkgs in multi_drops.values())
            lines.append(f"\n🗺️ **Drop analysis ({d})**")
            lines.append(f"{total_parcels} parcels → {unique_stops} stops "
                         f"({total_parcels/unique_stops:.1f} avg/stop)")
            lines.append(f"Multi-drops: {len(multi_drops)} stops, "
                         f"{multi_parcel_count} parcels "
                         f"({multi_parcel_count*100//max(total_parcels,1)}%)")
            top = sorted(multi_drops.items(), key=lambda x: -len(x[1]))[:5]
            if top:
                lines.append("Top drops:")
                for (_, _), pkgs in top:
                    sample = pkgs[0]
                    full = (sample.get('address') or '').strip()
                    first_line = full.split(',')[0].strip() if full else sample.get('postcode', '')
                    lines.append(f"  • {first_line} ×{len(pkgs)}")
        earnings_msg = '\n'.join(lines)
    except Exception:
        pass

    if earnings_msg.strip() and earnings_msg != msg:
        print(f"\n🔍 **Evri Scrape Complete**", flush=True)
        print(earnings_msg.replace('**', ''), flush=True)
        print(f" ⏱️ {elapsed_total/60:.1f} min | {grand_ok} uploaded, {grand_err} errors", flush=True)

    notify_webhook(earnings_msg, grand_ok, grand_err, bc_total, elapsed_total)


if __name__ == '__main__':
    main()
