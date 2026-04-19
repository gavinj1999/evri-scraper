#!/usr/bin/env python3
"""
Test the full flow with the corrected tap coordinates
"""
import sys
import os
import re
sys.path.insert(0, os.path.dirname(__file__))

from auto_scrape_all import go_to_manage_manifests, dump, tap, back, time, texts_all

def fixed_discover_rounds():
    """Modified round discovery with corrected tap coordinates"""
    print("=== Fixed Round Discovery ===")
    tree = go_to_manage_manifests()

    # Modified tap logic - tap on the right side of the Select area
    for el in tree.iter():
        t = el.get('text', '').strip()
        b = el.get('bounds', '')
        if t == 'Select' and b:
            nums = list(map(int, re.findall(r'\d+', b)))
            if len(nums) == 4:
                # Instead of center, tap on the right side
                x = nums[2] - 100  # Right side minus some margin
                y = (nums[1] + nums[3]) // 2  # Center Y
                print(f"Tapping at ({x}, {y}) - right side of bounds {b}")
                tap(x, y, 2.5)
                break

    # Get new tree with picker open
    time.sleep(0.5)
    tree = dump()

    rounds = []
    for el in tree.iter():
        if el.get('class','').endswith('RadioButton') and el.get('clickable')=='true':
            t = el.get('text','').strip()
            if re.match(r'^\d{5,7}$', t) and t not in rounds:
                rounds.append(t)

    print(f"Found rounds: {rounds}")
    # Press back to dismiss without selecting
    back(1.2)
    return rounds

def test_round_selection_and_dates(round_id):
    """Test selecting a round and getting dates"""
    print(f"\n=== Testing Round {round_id} Date Discovery ===")
    tree = go_to_manage_manifests()

    # Open round picker with corrected coordinates
    for el in tree.iter():
        t = el.get('text', '').strip()
        b = el.get('bounds', '')
        if t == 'Select' and b:
            nums = list(map(int, re.findall(r'\d+', b)))
            if len(nums) == 4:
                x = nums[2] - 100  # Right side
                y = (nums[1] + nums[3]) // 2  # Center Y
                tap(x, y, 2.5)
                break

    tree = dump()

    # Find and tap the desired round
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
                        print(f"Selecting round {round_id} at ({x}, {y})")
                        tap(x, y, 2.5)
                        break

    # Now should be back at manage manifests with round selected
    # Check if manifest selector appeared
    tree = dump()
    texts = texts_all(tree)

    print(f"After round selection - visible texts: {sorted(list(texts))}")

    # Look for manifest selector
    manifest_select_found = False
    for el in tree.iter():
        t = el.get('text', '').strip()
        if t == 'Manifest Select' or 'manifest' in t.lower():
            print(f"Found manifest-related element: '{t}' at {el.get('bounds', '')}")
            manifest_select_found = True

    if manifest_select_found:
        print("Manifest selector appeared - round selection worked!")
        return True
    else:
        print("Manifest selector not found")
        return False

def main():
    # Test fixed round discovery
    rounds = fixed_discover_rounds()

    if rounds:
        # Test selecting the first round
        test_round_selection_and_dates(rounds[0])
    else:
        print("No rounds found even with fixed method")

if __name__ == "__main__":
    main()