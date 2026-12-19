#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Sync official 2026 timetables from Mobility Cairo (RATP Dev) into schedules_official.json.
Fetches full-day schedules for all Metro Line 3 (GL3) and LRT stations across:
  - weekday (Sunday - Thursday)
  - friday
  - saturday

Run this anytime RATP Dev updates seasonal schedules (e.g. Ramadan / Summer / Winter),
then commit & push schedules_official.json to GitHub so Render deploys the update.
"""

import json
import os
import ssl
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_FILE = os.path.join(BASE_DIR, "schedules_official.json")
MOBILITY_API = "https://www.mobilitycairo.com/ar/pthv/get/stop-stoptimes-discovery"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "ar,en-US;q=0.9,en;q=0.8",
    "Referer": "https://www.mobilitycairo.com/ar",
}

CTX = ssl.create_default_context()


def get_next_dates_by_profile():
    """Find upcoming representative dates for weekday (Sunday), friday, saturday."""
    cairo_tz = timezone(timedelta(hours=2))
    today = datetime.now(cairo_tz).date()
    dates = {}
    for offset in range(0, 14):
        d = today + timedelta(days=offset)
        wd = d.weekday()  # Mon=0 .. Fri=4, Sat=5, Sun=6
        if wd == 4 and "friday" not in dates:
            dates["friday"] = d.strftime("%Y-%m-%d")
        elif wd == 5 and "saturday" not in dates:
            dates["saturday"] = d.strftime("%Y-%m-%d")
        elif wd == 6 and "weekday" not in dates:
            dates["weekday"] = d.strftime("%Y-%m-%d")
    return dates


def load_all_stop_ids():
    stop_ids = set()
    with open(os.path.join(BASE_DIR, "metro_line3_official_stops.json"), "r", encoding="utf-8") as f:
        for s in json.load(f):
            stop_ids.add(str(s["id"]))
    with open(os.path.join(BASE_DIR, "lrt_official_stops.json"), "r", encoding="utf-8") as f:
        for s in json.load(f):
            for sp in s.get("spoints", []):
                stop_ids.add(str(sp))
    return sorted(stop_ids)


def fetch_stop_day(stop_id, profile, date_str):
    url = f"{MOBILITY_API}?nbtimes=300&stop={stop_id}&reseau=&date={date_str}&heure=04:00:00"
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=25, context=CTX) as resp:
        raw = resp.read().decode("utf-8")
        if raw == "false":
            return stop_id, profile, {}, {}
        data = json.loads(raw)

    items_out = {}
    service_ids = {}
    for key, val in (data.get("items") or {}).items():
        # Only keep GL3 and LRT
        if not (key.startswith("L3-57") or key.startswith("LRT-14")):
            continue
        sched = val.get("Schedule") or []
        compact = []
        seen = set()
        for entry in sched:
            dep_raw = entry.get("DepTime", "")
            # Format: "DD/MM/YYYY HH:MM"
            hhmm = dep_raw.split(" ")[1] if " " in dep_raw else dep_raw
            if ":" not in hhmm:
                continue
            dest = (entry.get("to_stop_name") or entry.get("tripHeadsign") or "").strip()
            # Keep unique (date_prefix_order, hhmm, dest) while preserving chronological order
            day_part = dep_raw.split(" ")[0] if " " in dep_raw else date_str
            # Mark trains after midnight (next day) with "+1" internally for accurate sorting/filtering
            sig = (day_part, hhmm, dest)
            if sig in seen:
                continue
            seen.add(sig)
            h = int(hhmm.split(":")[0])
            # Normalize: if train is between 00:00 and 03:59 it's next-day tail service
            if h < 4 and day_part != date_str:
                hhmm_store = f"{h + 24:02d}:{hhmm.split(':')[1]}"
            else:
                hhmm_store = hhmm
            compact.append([hhmm_store, dest])
            sid = entry.get("ServiceId")
            if sid:
                service_ids[key] = sid
        if compact:
            items_out[key] = compact
    return stop_id, profile, items_out, service_ids


def main():
    stop_ids = load_all_stop_ids()
    dates = get_next_dates_by_profile()
    print(f"Syncing {len(stop_ids)} stops across profiles: {dates}", flush=True)

    result = {
        "meta": {
            "source": "https://www.mobilitycairo.com/ar/pthv/get/stop-stoptimes-discovery",
            "updated_at": datetime.now(timezone(timedelta(hours=2))).isoformat(),
            "dates_used": dates,
            "service_ids": {},
            "note": "Times >= 24:00 represent post-midnight continuation of that service day (e.g. 24:15 = 00:15 next day)."
        },
        "stops": {}
    }

    tasks = []
    with ThreadPoolExecutor(max_workers=6) as executor:
        for stop_id in stop_ids:
            for profile, date_str in dates.items():
                tasks.append(executor.submit(fetch_stop_day, stop_id, profile, date_str))

        done = 0
        errors = 0
        for fut in as_completed(tasks):
            done += 1
            try:
                stop_id, profile, items_out, sids = fut.result()
                result["stops"].setdefault(stop_id, {})[profile] = items_out
                for k, sid in sids.items():
                    result["meta"]["service_ids"].setdefault(profile, {})[k] = sid
            except Exception as e:
                errors += 1
                print(f"  [WARN] Task error: {e}", flush=True)
            if done % 30 == 0 or done == len(tasks):
                print(f"  Progress: {done}/{len(tasks)} (errors: {errors})", flush=True)

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, separators=(",", ":"))

    size_kb = os.path.getsize(OUTPUT_FILE) / 1024
    print(f"Saved {OUTPUT_FILE} ({size_kb:.1f} KB) with {len(result['stops'])} stops.", flush=True)


if __name__ == "__main__":
    main()
