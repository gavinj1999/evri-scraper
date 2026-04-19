#!/usr/bin/env python3
"""
Debug UI interaction for round discovery
"""
import sys
import os
import xml.etree.ElementTree as ET
import re
sys.path.insert(0, os.path.dirname(__file__))

from auto_scrape_all import go_to_manage_manifests, dump, tap, back, time

def debug_ui_elements():
    """Examine UI elements in detail"""
    print("=== Navigating to Manage Manifests ===")
    tree = go_to_manage_manifests()

    print("=== Examining all UI elements ===")
    elements = []
    for el in tree.iter():
        text = el.get('text', '').strip()
        bounds = el.get('bounds', '')
        clickable = el.get('clickable', 'false')
        class_name = el.get('class', '')
        if text or clickable == 'true':
            elements.append({
                'text': text,
                'bounds': bounds,
                'clickable': clickable,
                'class': class_name
            })

    print(f"Found {len(elements)} elements with text or clickable=true:")
    for i, el in enumerate(elements):
        print(f"  {i:2d}: text='{el['text']}', bounds={el['bounds']}, clickable={el['clickable']}, class={el['class']}")

    print("\n=== Looking for 'Select' elements specifically ===")
    select_elements = []
    for el in tree.iter():
        text = el.get('text', '').strip()
        bounds = el.get('bounds', '')
        if text == 'Select':
            select_elements.append({
                'text': text,
                'bounds': bounds,
                'clickable': el.get('clickable', 'false'),
                'class': el.get('class', '')
            })

    for i, el in enumerate(select_elements):
        print(f"  Select {i}: bounds={el['bounds']}, clickable={el['clickable']}, class={el['class']}")

    return tree, select_elements

def test_round_picker_open():
    """Try to open the round picker manually"""
    tree, select_elements = debug_ui_elements()

    if not select_elements:
        print("ERROR: No 'Select' elements found!")
        return False

    print("\n=== Attempting to tap first Select element ===")
    el = select_elements[0]
    bounds = el['bounds']

    if bounds:
        nums = list(map(int, re.findall(r'\d+', bounds)))
        if len(nums) == 4:
            # Original logic: center-x, bottom-third-y
            x = (nums[0] + nums[2]) // 2
            y = (nums[1] + nums[3] * 2) // 3
            print(f"Tapping at ({x}, {y}) - calculated from bounds {bounds}")

            tap(x, y, 2.5)

            # Check what happened
            print("=== After tap - checking UI state ===")
            new_tree = dump()
            new_texts = set()
            round_buttons = []

            for new_el in new_tree.iter():
                text = new_el.get('text', '').strip()
                if text:
                    new_texts.add(text)

                if new_el.get('class','').endswith('RadioButton') and new_el.get('clickable')=='true':
                    if re.match(r'^\d{5,7}$', text):
                        round_buttons.append(text)

            print(f"New visible texts: {sorted(list(new_texts))}")
            print(f"Found round RadioButtons: {round_buttons}")

            # Press back to dismiss
            back(1.2)
            return len(round_buttons) > 0
        else:
            print(f"ERROR: Could not parse bounds {bounds}")
            return False
    else:
        print("ERROR: Select element has no bounds")
        return False

def main():
    success = test_round_picker_open()
    print(f"\nResult: {'SUCCESS' if success else 'FAILED'} - Found rounds: {success}")

if __name__ == "__main__":
    main()