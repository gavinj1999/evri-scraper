#!/usr/bin/env python3
"""
Test progressing from round selection to manifest selection
"""
import sys
import os
import re
sys.path.insert(0, os.path.dirname(__file__))

from auto_scrape_all import go_to_manage_manifests, dump, tap, back, time, texts_all

def navigate_to_manifest_select():
    """Navigate step by step to manifest selection"""
    print("=== Step 1: Go to Manage Manifests ===")
    tree = go_to_manage_manifests()
    texts = texts_all(tree)
    print(f"Initial state: {sorted(list(texts))}")

    print("\n=== Step 2: Open Round Picker (fixed coordinates) ===")
    # Open round picker with corrected coordinates
    for el in tree.iter():
        t = el.get('text', '').strip()
        b = el.get('bounds', '')
        if t == 'Select' and b:
            nums = list(map(int, re.findall(r'\d+', b)))
            if len(nums) == 4:
                x = nums[2] - 100  # Right side
                y = (nums[1] + nums[3]) // 2  # Center Y
                print(f"Tapping round picker at ({x}, {y})")
                tap(x, y, 2.5)
                break

    tree = dump()
    texts = texts_all(tree)
    print(f"After opening round picker: {sorted(list(texts))}")

    print("\n=== Step 3: Select First Round (598208) ===")
    # Find and tap round 598208
    round_selected = False
    for el in tree.iter():
        if el.get('class','').endswith('RadioButton') and el.get('clickable')=='true':
            t = el.get('text','').strip()
            if t == '598208':
                b = el.get('bounds', '')
                if b:
                    nums = list(map(int, re.findall(r'\d+', b)))
                    if len(nums) == 4:
                        x = (nums[0] + nums[2]) // 2
                        y = (nums[1] + nums[3]) // 2
                        print(f"Selecting round 598208 at ({x}, {y})")
                        tap(x, y, 2.5)
                        round_selected = True
                        break

    if not round_selected:
        print("ERROR: Could not find round 598208 to select")
        return False

    tree = dump()
    texts = texts_all(tree)
    print(f"After selecting round: {sorted(list(texts))}")

    print("\n=== Step 4: Look for Manifest Selector ===")
    # Now look for manifest-related elements
    manifest_elements = []
    for el in tree.iter():
        t = el.get('text', '').strip()
        b = el.get('bounds', '')
        clickable = el.get('clickable', 'false')

        # Look for manifest-related text
        if t and ('manifest' in t.lower() or 'select' in t.lower()):
            manifest_elements.append({
                'text': t,
                'bounds': b,
                'clickable': clickable,
                'class': el.get('class', '')
            })

    print(f"Found {len(manifest_elements)} manifest-related elements:")
    for i, el in enumerate(manifest_elements):
        print(f"  {i}: text='{el['text']}', clickable={el['clickable']}, bounds={el['bounds']}")

    print("\n=== Step 5: Look for any new clickable elements ===")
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
        print(f"  {i}: text='{el['text']}', bounds={el['bounds']}, class={el['class']}")

    return True

def test_wait_for_manifest_select():
    """Test waiting a bit longer for UI to update"""
    print("\n=== Testing longer wait for UI updates ===")
    navigate_to_manifest_select()

    print("Waiting 5 seconds for potential UI updates...")
    time.sleep(5.0)

    tree = dump()
    texts = texts_all(tree)
    print(f"After 5 second wait: {sorted(list(texts))}")

    # Check specifically for manifest select text
    for text in texts:
        if 'manifest' in text.lower() and 'select' in text.lower():
            print(f"FOUND MANIFEST SELECT: '{text}'")

def main():
    test_wait_for_manifest_select()

if __name__ == "__main__":
    main()