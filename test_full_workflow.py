#!/usr/bin/env python3
"""
Test the complete workflow with proper timing
"""
import sys
import os
import re
from datetime import datetime, timedelta
sys.path.insert(0, os.path.dirname(__file__))

from auto_scrape_all import go_to_manage_manifests, dump, tap, back, time, texts_all

def wait_for_ui_change(expected_text, max_wait=10, check_interval=1):
    """Wait for specific text to appear in UI"""
    start_time = time.time()
    while time.time() - start_time < max_wait:
        tree = dump()
        texts = texts_all(tree)
        if expected_text in texts or any(expected_text in t for t in texts):
            return True
        time.sleep(check_interval)
    return False

def robust_round_discovery():
    """Robust round discovery with proper waiting"""
    print("=== Robust Round Discovery ===")
    tree = go_to_manage_manifests()

    # Open round picker with corrected coordinates
    print("Opening round picker...")
    for el in tree.iter():
        t = el.get('text', '').strip()
        b = el.get('bounds', '')
        if t == 'Select' and b:
            nums = list(map(int, re.findall(r'\d+', b)))
            if len(nums) == 4:
                x = nums[2] - 100  # Right side
                y = (nums[1] + nums[3]) // 2  # Center Y
                print(f"Tapping round picker at ({x}, {y})")
                tap(x, y, 1.0)  # Shorter initial wait
                break

    # Wait for round numbers to appear
    print("Waiting for round numbers to appear...")
    success = wait_for_ui_change("598208", max_wait=8)

    if not success:
        print("Round picker didn't open - trying again")
        back(1.0)
        return []

    tree = dump()
    rounds = []
    for el in tree.iter():
        if el.get('class','').endswith('RadioButton') and el.get('clickable')=='true':
            t = el.get('text','').strip()
            if re.match(r'^\d{5,7}$', t) and t not in rounds:
                rounds.append(t)

    print(f"Found rounds: {rounds}")
    back(1.2)  # Close picker
    return rounds

def test_round_selection_and_manifest_access(round_id):
    """Test selecting a round and accessing manifests"""
    print(f"\n=== Testing Round {round_id} Selection ===")
    tree = go_to_manage_manifests()

    # Step 1: Open round picker
    print("Step 1: Opening round picker...")
    for el in tree.iter():
        t = el.get('text', '').strip()
        b = el.get('bounds', '')
        if t == 'Select' and b:
            nums = list(map(int, re.findall(r'\d+', b)))
            if len(nums) == 4:
                x = nums[2] - 100  # Right side
                y = (nums[1] + nums[3]) // 2
                tap(x, y, 1.0)
                break

    # Step 2: Wait for rounds to appear and select
    if wait_for_ui_change("598208", max_wait=8):
        print(f"Step 2: Selecting round {round_id}...")
        tree = dump()

        for el in tree.iter():
            if el.get('class','').endswith('RadioButton') and el.get('clickable')=='true':
                t = el.get('text','').strip()
                if t == round_id:
                    b = el.get('bounds', '')
                    if b:
                        nums = list(map(int, re.findall(r'\d+', b)))
                        if len(nums) == 4:
                            x = (nums[0] + nums[2]) // 2
                            y = (nums[1] + nums[3]) // 2
                            print(f"Tapping round {round_id} at ({x}, {y})")
                            tap(x, y, 2.0)
                            break

        # Step 3: Wait for manifest selector to appear
        print("Step 3: Waiting for manifest selector...")
        time.sleep(3.0)  # Give it time to load

        tree = dump()
        texts = texts_all(tree)
        print(f"After round selection: {sorted(list(texts))}")

        # Look for manifest selector or date elements
        manifest_found = False
        date_elements = []

        for el in tree.iter():
            t = el.get('text', '').strip()
            # Look for date patterns (DD/MM/YYYY)
            if re.match(r'^\d{2}/\d{2}/\d{4}$', t):
                date_elements.append(t)
            # Look for manifest select text
            if 'manifest select' in t.lower():
                manifest_found = True
                print(f"Found manifest selector: '{t}' at {el.get('bounds', '')}")

        if date_elements:
            print(f"Found date elements: {date_elements}")
            return date_elements
        elif manifest_found:
            print("Found manifest selector text")
            return ["manifest_selector_found"]
        else:
            print("No manifest selector or dates found yet")

            # Try looking for any new Select elements that might be the manifest picker
            select_elements = []
            for el in tree.iter():
                t = el.get('text', '').strip()
                if t == 'Select':
                    select_elements.append(el.get('bounds', ''))

            if len(select_elements) > 1:
                print(f"Found {len(select_elements)} Select elements - may need to tap the second one")
                return ["multiple_selects"]

    return []

def main():
    # Test round discovery
    rounds = robust_round_discovery()

    if rounds:
        print(f"Successfully discovered rounds: {rounds}")
        # Test accessing manifests for the first round
        result = test_round_selection_and_manifest_access(rounds[0])
        if result:
            print(f"Success accessing manifests: {result}")
        else:
            print("Failed to access manifests")
    else:
        print("Failed to discover any rounds")

if __name__ == "__main__":
    main()