#!/usr/bin/env python3
"""
Find all clickable elements in the current view
"""
import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

from auto_scrape_all import go_to_manage_manifests, dump, tap, back, time

def find_all_clickable():
    """Find all clickable elements"""
    print("=== Going to Manage Manifests ===")
    tree = go_to_manage_manifests()

    print("=== Finding all clickable elements ===")
    clickable_elements = []

    for el in tree.iter():
        if el.get('clickable') == 'true':
            clickable_elements.append({
                'text': el.get('text', '').strip(),
                'bounds': el.get('bounds', ''),
                'class': el.get('class', ''),
                'content_desc': el.get('content-desc', ''),
                'resource_id': el.get('resource-id', '')
            })

    print(f"Found {len(clickable_elements)} clickable elements:")
    for i, el in enumerate(clickable_elements):
        print(f"  {i:2d}: text='{el['text']}', bounds={el['bounds']}")
        print(f"       class={el['class']}, content-desc='{el['content_desc']}'")
        print(f"       resource-id={el['resource_id']}")
        print()

    return clickable_elements

def test_tap_clickable_elements():
    """Test tapping each clickable element to see what happens"""
    clickables = find_all_clickable()

    for i, el in enumerate(clickables):
        bounds = el['bounds']
        if not bounds:
            continue

        try:
            import re
            nums = list(map(int, re.findall(r'\d+', bounds)))
            if len(nums) == 4:
                x = (nums[0] + nums[2]) // 2
                y = (nums[1] + nums[3]) // 2

                print(f"=== Testing clickable element {i}: '{el['text']}' at ({x},{y}) ===")
                tap(x, y, 1.5)

                # Check what happened
                new_tree = dump()
                new_texts = set()
                for new_el in new_tree.iter():
                    text = new_el.get('text', '').strip()
                    if text:
                        new_texts.add(text)

                print(f"After tap - new texts: {sorted(list(new_texts))}")

                # Check if we see any round numbers (5-7 digits)
                round_numbers = []
                for text in new_texts:
                    if re.match(r'^\d{5,7}$', text):
                        round_numbers.append(text)

                if round_numbers:
                    print(f"FOUND ROUND NUMBERS: {round_numbers}")
                    back(1.2)  # Close picker and return
                    return round_numbers

                # Check if we need to go back
                if 'Manage Manifests' not in new_texts:
                    back(1.2)

        except Exception as e:
            print(f"Error testing element {i}: {e}")
            continue

    return []

def main():
    round_numbers = test_tap_clickable_elements()
    if round_numbers:
        print(f"SUCCESS: Found round numbers {round_numbers}")
    else:
        print("FAILED: Could not find any round numbers")

if __name__ == "__main__":
    main()