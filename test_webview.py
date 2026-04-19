#!/usr/bin/env python3
"""
Test interacting with WebView elements differently
"""
import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

from auto_scrape_all import go_to_manage_manifests, dump, tap, back, time, adb

def examine_webview():
    """Examine the WebView content more carefully"""
    print("=== Going to Manage Manifests ===")
    tree = go_to_manage_manifests()

    print("=== Examining WebView structure ===")
    for el in tree.iter():
        class_name = el.get('class', '')
        if 'WebView' in class_name:
            print(f"WebView element: {el.tag}, class={class_name}, bounds={el.get('bounds', '')}")
            # Look at children
            for child in el:
                print(f"  Child: {child.tag}, text='{child.get('text', '')}', bounds={child.get('bounds', '')}")

def test_different_tap_methods():
    """Try different ways to tap the Select area"""
    print("=== Testing different tap methods for Select area ===")
    tree = go_to_manage_manifests()

    # The Select area is at bounds=[51,585][882,717]
    # Try tapping at different points within this area

    test_points = [
        (466, 650),  # Center
        (100, 650),  # Left side
        (800, 650),  # Right side
        (466, 600),  # Top
        (466, 700),  # Bottom
    ]

    for x, y in test_points:
        print(f"Trying tap at ({x}, {y})")
        tap(x, y, 2.0)

        # Check for changes
        new_tree = dump()
        texts = []
        round_candidates = []

        for el in new_tree.iter():
            text = el.get('text', '').strip()
            if text:
                texts.append(text)
                # Look for round numbers
                import re
                if re.match(r'^\d{5,7}$', text):
                    round_candidates.append(text)

        if round_candidates:
            print(f"SUCCESS! Found rounds: {round_candidates}")
            back(1.2)
            return round_candidates

        # Check if anything changed
        if 'Round number' not in texts:
            print("UI changed - going back")
            back(1.2)
            # Re-navigate
            tree = go_to_manage_manifests()

    return []

def test_scroll_in_area():
    """Try scrolling in the Select area to see if it reveals options"""
    print("=== Testing scroll in Select area ===")
    tree = go_to_manage_manifests()

    # Scroll down in the select area
    center_x = 466
    center_y = 650

    print(f"Scrolling down at ({center_x}, {center_y})")
    adb('input', 'swipe', str(center_x), str(center_y), str(center_x), str(center_y - 200), '500')
    time.sleep(1.5)

    new_tree = dump()
    texts = []
    for el in new_tree.iter():
        text = el.get('text', '').strip()
        if text:
            texts.append(text)

    print(f"After scroll - visible texts: {sorted(texts)}")

    # Try scrolling up
    print(f"Scrolling up at ({center_x}, {center_y})")
    adb('input', 'swipe', str(center_x), str(center_y), str(center_x), str(center_y + 200), '500')
    time.sleep(1.5)

    return []

def main():
    examine_webview()
    rounds = test_different_tap_methods()

    if not rounds:
        test_scroll_in_area()

    if rounds:
        print(f"Found rounds: {rounds}")
    else:
        print("No rounds found with any method")

if __name__ == "__main__":
    main()