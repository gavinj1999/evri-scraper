#!/usr/bin/env python3
"""
Manual check of what's actually available in the app
"""
import sys
import os
import re
sys.path.insert(0, os.path.dirname(__file__))

from auto_scrape_all import go_to_manage_manifests, dump, tap, back, time, texts_all

def check_current_app_state():
    """Check what's currently visible in the app"""
    print("=== Checking Current App State ===")

    tree = dump()
    texts = texts_all(tree)
    print(f"Current visible texts: {sorted(list(texts))}")

    # Check if we're already on a detail page
    if any(re.match(r'^\d+ manifest items$', t) for t in texts):
        print("Already on a detail page with manifest items!")
        return True

    # Check if we see any dates
    dates = []
    for text in texts:
        if re.match(r'^\d{2}/\d{2}/\d{4}$', text):
            dates.append(text)

    if dates:
        print(f"Dates visible: {dates}")
        return True

    return False

def navigate_and_examine_thoroughly():
    """Navigate step by step and examine everything"""
    print("=== Thorough Navigation and Examination ===")

    # Start from manifests menu
    print("1. Going to manifests menu...")
    from auto_scrape_all import go_to_manifests_menu
    go_to_manifests_menu()

    tree = dump()
    texts = texts_all(tree)
    print(f"Manifests menu: {sorted(list(texts))}")

    # Go to manage manifests
    print("2. Going to manage manifests...")
    tree = go_to_manage_manifests()
    texts = texts_all(tree)
    print(f"Manage manifests: {sorted(list(texts))}")

    # Try the round picker multiple times with different waits
    print("3. Testing round picker with multiple attempts...")
    for attempt in range(3):
        print(f"   Attempt {attempt + 1}:")

        # Find Select element
        select_found = False
        for el in tree.iter():
            t = el.get('text', '').strip()
            b = el.get('bounds', '')
            if t == 'Select' and b:
                nums = list(map(int, re.findall(r'\d+', b)))
                if len(nums) == 4:
                    x = nums[2] - 100
                    y = (nums[1] + nums[3]) // 2
                    print(f"      Tapping at ({x}, {y})")
                    tap(x, y, 1.0)
                    select_found = True
                    break

        if not select_found:
            print("      ERROR: No Select element found")
            continue

        # Wait and check
        for wait_time in [1, 2, 3, 5]:
            time.sleep(1.0)
            tree = dump()
            texts = texts_all(tree)

            # Count round numbers
            round_count = sum(1 for t in texts if re.match(r'^\d{5,7}$', t))
            if round_count > 0:
                print(f"      SUCCESS after {wait_time}s: {round_count} rounds found")
                print(f"      Rounds: {[t for t in texts if re.match(r'^\d{5,7}$', t)]}")

                # Now try to select first round (598208)
                print(f"      Trying to select round 598208...")
                round_selected = False

                for el in tree.iter():
                    if el.get('class','').endswith('RadioButton') and el.get('clickable')=='true':
                        t = el.get('text','').strip()
                        if t == '598208':
                            b = el.get('bounds', '')
                            if b:
                                nums = list(map(int, re.findall(r'\d+', b)))
                                if len(nums) == 4:
                                    rx = (nums[0] + nums[2]) // 2
                                    ry = (nums[1] + nums[3]) // 2
                                    print(f"         Tapping round at ({rx}, {ry})")
                                    tap(rx, ry, 2.0)
                                    round_selected = True
                                    break

                if round_selected:
                    # Wait and check what happens
                    print("         Waiting for response...")
                    time.sleep(3.0)
                    tree = dump()
                    texts = texts_all(tree)
                    print(f"         After round selection: {sorted(list(texts))}")

                    # Look for manifest dates or selector
                    dates = [t for t in texts if re.match(r'^\d{2}/\d{2}/\d{4}$', t)]
                    if dates:
                        print(f"         FOUND DATES: {dates}")
                        return dates

                    # Look for "Manifest Select" or similar
                    for text in texts:
                        if 'manifest' in text.lower() and 'select' in text.lower():
                            print(f"         FOUND MANIFEST SELECTOR: '{text}'")

                # Reset for next attempt
                back(1.5)
                tree = go_to_manage_manifests()
                return None

        print(f"      Failed after {wait_time}s")
        # Reset for next attempt
        tree = go_to_manage_manifests()

    return None

def main():
    # First check current state
    has_data = check_current_app_state()

    if not has_data:
        # Do thorough navigation
        result = navigate_and_examine_thoroughly()
        if result:
            print(f"SUCCESS: Found dates {result}")
        else:
            print("FAILED: No dates found through any method")

if __name__ == "__main__":
    main()