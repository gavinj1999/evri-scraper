#!/usr/bin/env python3
"""
Debug round selection process step by step
"""
import sys
import os
import re
sys.path.insert(0, os.path.dirname(__file__))

from auto_scrape_all import go_to_manage_manifests, dump, tap, back, time, texts_all

def debug_round_selection_step_by_step():
    """Debug each step of round selection"""
    print("=== Starting Debug Session ===")

    # Start fresh
    tree = go_to_manage_manifests()
    texts = texts_all(tree)
    print(f"1. Initial state: {sorted(list(texts))}")

    # Open round picker
    print("\n2. Opening round picker...")
    for el in tree.iter():
        t = el.get('text', '').strip()
        b = el.get('bounds', '')
        if t == 'Select' and b:
            nums = list(map(int, re.findall(r'\d+', b)))
            if len(nums) == 4:
                x = nums[2] - 100
                y = (nums[1] + nums[3]) // 2
                print(f"   Tapping at ({x}, {y})")
                tap(x, y, 1.0)
                break

    # Check immediate result
    time.sleep(2.0)
    tree = dump()
    texts = texts_all(tree)
    print(f"   After tap: {sorted(list(texts))}")

    # Wait for rounds to appear
    print("\n3. Waiting for rounds to fully load...")
    time.sleep(3.0)
    tree = dump()
    texts = texts_all(tree)
    print(f"   After wait: {sorted(list(texts))}")

    # Check what round RadioButtons are available
    print("\n4. Examining RadioButton elements...")
    round_buttons = []
    for el in tree.iter():
        if el.get('class','').endswith('RadioButton') and el.get('clickable')=='true':
            t = el.get('text','').strip()
            b = el.get('bounds', '')
            if re.match(r'^\d{5,7}$', t):
                round_buttons.append({'text': t, 'bounds': b})

    print(f"   Found {len(round_buttons)} round buttons:")
    for i, btn in enumerate(round_buttons):
        print(f"     {i}: {btn['text']} at {btn['bounds']}")

    if not round_buttons:
        print("   ERROR: No round buttons found!")
        return False

    # Try selecting the first round
    print(f"\n5. Selecting round {round_buttons[0]['text']}...")
    b = round_buttons[0]['bounds']
    nums = list(map(int, re.findall(r'\d+', b)))
    if len(nums) == 4:
        x = (nums[0] + nums[2]) // 2
        y = (nums[1] + nums[3]) // 2
        print(f"   Tapping at ({x}, {y})")
        tap(x, y, 1.0)

        # Check immediate response
        time.sleep(1.0)
        tree = dump()
        texts = texts_all(tree)
        print(f"   Immediate after round tap: {sorted(list(texts))}")

        # Wait a bit more
        time.sleep(3.0)
        tree = dump()
        texts = texts_all(tree)
        print(f"   After longer wait: {sorted(list(texts))}")

        # Check for UI changes
        print("\n6. Looking for UI changes after round selection...")

        # Check all elements again
        all_elements = []
        for el in tree.iter():
            t = el.get('text', '').strip()
            clickable = el.get('clickable', 'false')
            if t or clickable == 'true':
                all_elements.append({
                    'text': t,
                    'clickable': clickable,
                    'bounds': el.get('bounds', ''),
                    'class': el.get('class', '')
                })

        print(f"   Found {len(all_elements)} elements with text or clickable:")
        for i, el in enumerate(all_elements[:15]):  # Show first 15
            print(f"     {i:2d}: '{el['text']}' clickable={el['clickable']}")

    return True

def try_different_approach():
    """Try a completely different approach - maybe the UI flow has changed"""
    print("\n=== Trying Different Approach ===")

    # Maybe we need to press back to close the round picker after selection?
    tree = go_to_manage_manifests()

    # Open picker
    for el in tree.iter():
        t = el.get('text', '').strip()
        if t == 'Select':
            b = el.get('bounds', '')
            if b:
                nums = list(map(int, re.findall(r'\d+', b)))
                if len(nums) == 4:
                    tap(nums[2] - 100, (nums[1] + nums[3]) // 2, 1.0)
                    break

    time.sleep(3.0)

    # Select round
    tree = dump()
    for el in tree.iter():
        if el.get('class','').endswith('RadioButton') and el.get('clickable')=='true':
            t = el.get('text','').strip()
            if t == '598208':
                b = el.get('bounds', '')
                if b:
                    nums = list(map(int, re.findall(r'\d+', b)))
                    if len(nums) == 4:
                        tap((nums[0] + nums[2]) // 2, (nums[1] + nums[3]) // 2, 1.0)
                        break

    # Try pressing back to close picker
    print("   Trying back button to close picker...")
    back(2.0)

    tree = dump()
    texts = texts_all(tree)
    print(f"   After back button: {sorted(list(texts))}")

    # Now check if manifest selector appears
    for el in tree.iter():
        t = el.get('text', '').strip()
        if 'manifest' in t.lower() and 'select' in t.lower():
            print(f"   FOUND MANIFEST SELECTOR: '{t}' at {el.get('bounds', '')}")
            return True

    return False

def main():
    success1 = debug_round_selection_step_by_step()
    if success1:
        success2 = try_different_approach()
        if not success2:
            print("\nStill no manifest selector found. UI may have changed significantly.")
    else:
        print("\nFailed at basic round selection.")

if __name__ == "__main__":
    main()