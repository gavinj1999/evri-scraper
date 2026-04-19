#!/usr/bin/env python3
"""
Test the date discovery process specifically
"""
import sys
import os
import re
sys.path.insert(0, os.path.dirname(__file__))

from auto_scrape_all import (go_to_manage_manifests, dump, tap, back, time,
                           texts_all, rb_by_partial, go_to_manifests_menu)

def test_date_discovery_step_by_step():
    """Test the date discovery process step by step"""
    print("=== Testing Date Discovery for Round 598208 ===")

    # Step 1: Go to manage manifests
    print("Step 1: Navigate to Manage Manifests...")
    tree = go_to_manage_manifests()
    texts = texts_all(tree)
    print(f"Initial texts: {sorted(list(texts))}")

    # Step 2: Open round picker with fixed coordinates
    print("Step 2: Open round picker...")
    for el in tree.iter():
        t = el.get('text', '').strip()
        b = el.get('bounds', '')
        if t == 'Select' and b:
            nums = list(map(int, re.findall(r'\d+', b)))
            if len(nums) == 4:
                print(f"Tapping round picker at ({nums[2] - 100}, {(nums[1] + nums[3]) // 2})")
                tap(nums[2] - 100, (nums[1] + nums[3]) // 2, 2.5)
                break

    # Step 3: Wait and verify rounds appeared
    print("Step 3: Waiting for rounds to appear...")
    time.sleep(3.0)
    tree = dump()
    texts = texts_all(tree)
    print(f"After opening picker: {sorted(list(texts))}")

    # Check for rounds
    rounds_found = []
    for text in texts:
        if re.match(r'^\d{5,7}$', text):
            rounds_found.append(text)

    if not rounds_found:
        print("ERROR: No rounds found in picker")
        return False

    print(f"Found rounds: {rounds_found}")

    # Step 4: Select round 598208
    print("Step 4: Selecting round 598208...")
    rc = rb_by_partial(tree, '598208')
    if not rc:
        print("ERROR: Could not find round 598208 button")
        back(1.0)
        return False

    tap(rc[0], rc[1], 3.0)

    # Step 5: Check what happens after round selection
    print("Step 5: Checking UI after round selection...")
    tree = dump()
    texts = texts_all(tree)
    print(f"After round selection: {sorted(list(texts))}")

    # Step 6: Look for manifest selector
    print("Step 6: Looking for manifest selector...")
    manifest_selector_found = False

    # Check for common manifest selector patterns
    manifest_patterns = ['Manifest Select', 'Select manifest', 'manifest select']
    for text in texts:
        for pattern in manifest_patterns:
            if pattern.lower() in text.lower():
                print(f"FOUND: '{text}' (matches pattern '{pattern}')")
                manifest_selector_found = True

    # Check for date patterns (DD/MM/YYYY)
    dates_found = []
    for text in texts:
        if re.match(r'^\d{2}/\d{2}/\d{4}$', text):
            dates_found.append(text)

    if dates_found:
        print(f"FOUND DATES: {dates_found}")
        return True

    # Check all clickable elements that might be the manifest selector
    print("Step 7: Examining all clickable elements...")
    clickable_elements = []
    for el in tree.iter():
        if el.get('clickable') == 'true':
            clickable_elements.append({
                'text': el.get('text', '').strip(),
                'bounds': el.get('bounds', ''),
                'class': el.get('class', '')
            })

    print(f"Found {len(clickable_elements)} clickable elements:")
    for i, el in enumerate(clickable_elements):
        print(f"  {i}: '{el['text']}' at {el['bounds']}")

    # Check if any elements contain 'Select' text
    select_elements = []
    for el in tree.iter():
        text = el.get('text', '').strip()
        if text == 'Select':
            select_elements.append({
                'text': text,
                'bounds': el.get('bounds', ''),
                'clickable': el.get('clickable', 'false')
            })

    print(f"Found {len(select_elements)} 'Select' elements:")
    for i, el in enumerate(select_elements):
        print(f"  {i}: clickable={el['clickable']}, bounds={el['bounds']}")

    return manifest_selector_found or len(dates_found) > 0

def test_manual_manifest_access():
    """Try to manually access manifests by trying different UI interactions"""
    print("\n=== Manual Manifest Access Test ===")

    # Reset to clean state
    go_to_manifests_menu()
    tree = go_to_manage_manifests()

    # Look for any different way to access manifests
    # Maybe there's a different UI flow now?

    print("Current manage manifests view:")
    for el in tree.iter():
        text = el.get('text', '').strip()
        bounds = el.get('bounds', '')
        clickable = el.get('clickable', 'false')
        if text and (clickable == 'true' or 'select' in text.lower() or 'manifest' in text.lower()):
            print(f"  '{text}' - clickable: {clickable}, bounds: {bounds}")

def main():
    success = test_date_discovery_step_by_step()
    if not success:
        test_manual_manifest_access()
        print("\nConclusion: Date discovery process is not working as expected.")
        print("The UI flow may have changed since the scraper was written.")

if __name__ == "__main__":
    main()