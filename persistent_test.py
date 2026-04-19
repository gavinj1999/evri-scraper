#!/usr/bin/env python3
"""
More persistent testing - sometimes the round picker takes longer to respond
"""
import sys
import os
import re
sys.path.insert(0, os.path.dirname(__file__))

from auto_scrape_all import go_to_manage_manifests, dump, tap, back, time, texts_all

def persistent_round_picker_test():
    """Try multiple times and methods to open round picker"""
    print("=== Persistent Round Picker Test ===")

    tree = go_to_manage_manifests()

    # Find the Select element bounds
    select_bounds = None
    for el in tree.iter():
        t = el.get('text', '').strip()
        if t == 'Select':
            select_bounds = el.get('bounds', '')
            break

    if not select_bounds:
        print("ERROR: No Select element found")
        return False

    nums = list(map(int, re.findall(r'\d+', select_bounds)))
    if len(nums) != 4:
        print(f"ERROR: Invalid bounds {select_bounds}")
        return False

    # Try multiple tap positions within the Select area
    test_positions = [
        # (description, x, y)
        ("right side", nums[2] - 100, (nums[1] + nums[3]) // 2),
        ("center", (nums[0] + nums[2]) // 2, (nums[1] + nums[3]) // 2),
        ("left side", nums[0] + 100, (nums[1] + nums[3]) // 2),
        ("bottom right", nums[2] - 50, nums[3] - 50),
        ("top right", nums[2] - 50, nums[1] + 50),
    ]

    for desc, x, y in test_positions:
        print(f"\n--- Trying {desc} at ({x}, {y}) ---")

        # Tap and wait
        tap(x, y, 1.0)

        # Check immediately
        tree = dump()
        texts = texts_all(tree)
        print(f"Immediate result: {len(texts)} visible texts")

        # Check for round numbers
        round_count = 0
        for text in texts:
            if re.match(r'^\d{5,7}$', text):
                round_count += 1

        if round_count > 0:
            print(f"SUCCESS! Found {round_count} round numbers immediately")
            return True

        # Wait longer and check again
        for wait_time in [1, 2, 3, 5]:
            time.sleep(1.0)  # Wait 1 more second
            tree = dump()
            texts = texts_all(tree)

            round_count = 0
            for text in texts:
                if re.match(r'^\d{5,7}$', text):
                    round_count += 1

            if round_count > 0:
                print(f"SUCCESS! Found {round_count} round numbers after {wait_time} seconds")
                return True

        # Reset - go back to manage manifests
        back(1.0)
        tree = go_to_manage_manifests()

    print("FAILED: Could not open round picker with any method")
    return False

def test_if_rounds_are_already_visible():
    """Maybe the rounds are already shown and we don't need to open a picker?"""
    print("\n=== Checking if rounds are already visible ===")

    tree = go_to_manage_manifests()
    texts = texts_all(tree)

    round_numbers = []
    for text in texts:
        if re.match(r'^\d{5,7}$', text):
            round_numbers.append(text)

    if round_numbers:
        print(f"Rounds already visible: {round_numbers}")
        return True

    print("No rounds visible in manage manifests view")

    # Check all clickable elements to see if any lead to rounds
    print("Checking all clickable elements...")

    clickable_count = 0
    for el in tree.iter():
        if el.get('clickable') == 'true':
            clickable_count += 1
            text = el.get('text', '').strip()
            bounds = el.get('bounds', '')
            print(f"  Clickable: '{text}' at {bounds}")

    print(f"Total clickable elements: {clickable_count}")
    return False

def main():
    # First check if rounds are already visible
    already_visible = test_if_rounds_are_already_visible()

    if not already_visible:
        # Try persistent round picker opening
        success = persistent_round_picker_test()
        if not success:
            print("\nConclusion: Round picker is not responding to any tap method")
            print("This suggests either:")
            print("1. The UI has changed significantly since the scraper was written")
            print("2. The app needs to be in a different state")
            print("3. There's a different interaction method needed")

if __name__ == "__main__":
    main()