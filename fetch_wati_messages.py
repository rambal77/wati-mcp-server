#!/usr/bin/env python3
"""
Fetch total WhatsApp message count from WATI for a given date range.
Run this from a machine whose IP is whitelisted in your WATI dashboard.

Usage:
    python fetch_wati_messages.py
"""

import json
import sys
from datetime import datetime
import requests

# ─── Configuration ─────────────────────────────────────────────────────────────

BASE_URL   = "https://live-mt-server.wati.io/364490"
AUTH_TOKEN = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"
    ".eyJ1bmlxdWVfbmFtZSI6ImRpZ2l0YWxAYXNwaXJhLmNvLmluIiwibmFtZWlkIjoiZGlnaXRhbEBhc3BpcmEuY28uaW4iLCJlbWFpbCI6ImRpZ2l0YWxAYXNwaXJhLmNvLmluIiwiYXV0aF90aW1lIjoiMDQvMjkvMjAyNiAxMDo0MDoxOCIsInRlbmFudF9pZCI6IjM2NDQ5MCIsImRiX25hbWUiOiJtdC1wcm9kLVRlbmFudHMiLCJodHRwOi8vc2NoZW1hcy5taWNyb3NvZnQuY29tL3dzLzIwMDgvMDYvaWRlbnRpdHkvY2xhaW1zL3JvbGUiOiJBRE1JTklTVFJBVE9SIiwiZXhwIjoyNTM0MDIzMDA4MDAsImlzcyI6IkNsYXJlX0FJIiwiYXVkIjoiQ2xhcmVfQUkifQ"
    ".x8OUZEvkSrG8cxR-Oswlu00doOReMBh73PhunaatuVI"
)

START_DATE = datetime(2026, 4, 1)
END_DATE   = datetime(2026, 4, 29, 23, 59, 59)

HEADERS = {
    "Authorization": f"Bearer {AUTH_TOKEN}",
    "Content-Type":  "application/json",
}

# ─── Helpers ────────────────────────────────────────────────────────────────────

def get(endpoint: str, params: dict = None) -> dict:
    url = f"{BASE_URL}/{endpoint}"
    r = requests.get(url, headers=HEADERS, params=params, timeout=30)
    r.raise_for_status()
    return r.json()


def parse_ts(raw) -> datetime | None:
    if not raw:
        return None
    try:
        if isinstance(raw, str):
            return datetime.fromisoformat(raw.replace("Z", "+00:00")).replace(tzinfo=None)
        if isinstance(raw, (int, float)):
            return datetime.fromtimestamp(raw)
    except Exception:
        return None


# ─── Step 1: collect all contacts ──────────────────────────────────────────────

def fetch_all_contacts() -> list[dict]:
    contacts = []
    page = 1
    while True:
        data = get("api/ext/v3/contacts", {"page_size": 100, "page_number": page})
        batch = data.get("contact_list", data.get("contacts", []))
        if not batch:
            break
        contacts.extend(batch)
        print(f"  contacts fetched so far: {len(contacts)}", end="\r")
        if len(batch) < 100:
            break
        page += 1
    print()
    return contacts


# ─── Step 2: collect messages per contact ──────────────────────────────────────

def fetch_messages_in_range(target: str) -> list[dict]:
    results = []
    page = 1
    while True:
        data = get(
            f"api/ext/v3/conversations/{target}/messages",
            {"page_size": 100, "page_number": page},
        )
        batch = data.get("message_list", data.get("messages", []))
        if not batch:
            break

        oldest_ts = None
        for msg in batch:
            ts = parse_ts(msg.get("created") or msg.get("timestamp"))
            if ts and START_DATE <= ts <= END_DATE:
                results.append(msg)
            if ts:
                oldest_ts = ts  # last item is oldest (newest-first ordering)

        # Stop paginating this contact once we've gone past START_DATE
        if oldest_ts and oldest_ts < START_DATE:
            break
        if len(batch) < 100:
            break
        page += 1
    return results


# ─── Main ───────────────────────────────────────────────────────────────────────

def main():
    print(f"Date range : {START_DATE.date()} → {END_DATE.date()}")
    print(f"API base   : {BASE_URL}")
    print()

    print("Fetching contacts …")
    contacts = fetch_all_contacts()
    print(f"Total contacts: {len(contacts)}\n")

    all_messages = []
    for i, contact in enumerate(contacts, 1):
        target = contact.get("phone") or contact.get("wa_id") or contact.get("id")
        name   = contact.get("name", "unknown")
        if not target:
            continue
        msgs = fetch_messages_in_range(target)
        all_messages.extend(msgs)
        print(f"[{i}/{len(contacts)}] {name} ({target})  →  {len(msgs)} messages in range  "
              f"(running total: {len(all_messages)})")

    print()
    print("=" * 50)
    print(f"  Date range : {START_DATE.date()} to {END_DATE.date()}")
    print(f"  Total messages (count) : {len(all_messages)}")
    print("=" * 50)

    # Optionally dump to JSON
    out_file = "wati_messages_apr2026.json"
    with open(out_file, "w") as f:
        json.dump({"total_count": len(all_messages), "messages": all_messages}, f, indent=2)
    print(f"\nFull data saved to: {out_file}")


if __name__ == "__main__":
    main()
