#!/usr/bin/env python3
"""
Debug script to test round and date discovery independently
"""
import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

from auto_scrape_all import discover_rounds, get_dates_for_round, go_to_manage_manifests, dump, texts_all, screen_state

def debug_rounds():
    """Test round discovery"""
    print("=== Testing Round Discovery ===")
    try:
        rounds = discover_rounds()
        print(f"Found rounds: {rounds}")
        return rounds
    except Exception as e:
        print(f"Error discovering rounds: {e}")
        return []

def debug_screen_state():
    """Check current screen state"""
    print("=== Current Screen State ===")
    try:
        tree = dump()
        state = screen_state(tree)
        texts = texts_all(tree)
        print(f"Screen state: {state}")
        print(f"Visible texts (first 20): {list(texts)[:20]}")
        return state, texts
    except Exception as e:
        print(f"Error checking screen state: {e}")
        return None, []

def debug_dates_for_round(round_id):
    """Test date discovery for a specific round"""
    print(f"=== Testing Date Discovery for Round {round_id} ===")
    try:
        dmy_dates, iso_dates = get_dates_for_round(round_id)
        print(f"DMY dates: {dmy_dates[:5]}...")  # First 5
        print(f"ISO dates: {iso_dates[:5]}...")  # First 5
        return dmy_dates, iso_dates
    except Exception as e:
        print(f"Error getting dates for round {round_id}: {e}")
        return [], []

def main():
    # First check screen state
    state, texts = debug_screen_state()

    # Try discovering rounds
    rounds = debug_rounds()

    # If we got rounds, test date discovery for the first one
    if rounds:
        round_to_test = rounds[0]
        dmy_dates, iso_dates = debug_dates_for_round(round_to_test)

if __name__ == "__main__":
    main()