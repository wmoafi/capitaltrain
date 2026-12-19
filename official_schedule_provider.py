#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Shared official schedule lookup using schedules_official.json.
Provides an exact fallback when live requests to Mobility Cairo are blocked (e.g. 403 on cloud IPs)
or temporarily unreachable, returning the exact Mobility Cairo JSON schema.
"""

import json
import os
from datetime import datetime, timedelta, timezone

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SCHEDULES_FILE = os.path.join(BASE_DIR, "schedules_official.json")

_CACHE = None
_CACHE_MTIME = None

LINE_META = {
    "L3-57_0": {"ShortName": "GL3", "LongName": "الخط ٣ الأخضر", "Direction": "0", "RouteId": "L3-57", "Color": "00AB8E"},
    "L3-57_1": {"ShortName": "GL3", "LongName": "الخط ٣ الأخضر", "Direction": "1", "RouteId": "L3-57", "Color": "00AB8E"},
    "LRT-14_0": {"ShortName": "LRT", "LongName": "LRT Route", "Direction": "0", "RouteId": "LRT-14", "Color": "9F1E31"},
    "LRT-14_1": {"ShortName": "LRT", "LongName": "LRT Route", "Direction": "1", "RouteId": "LRT-14", "Color": "9F1E31"},
}


def _load_db():
    global _CACHE, _CACHE_MTIME
    if not os.path.exists(SCHEDULES_FILE):
        return None
    try:
        mtime = os.path.getmtime(SCHEDULES_FILE)
        if _CACHE is None or _CACHE_MTIME != mtime:
            with open(SCHEDULES_FILE, "r", encoding="utf-8") as f:
                _CACHE = json.load(f)
            _CACHE_MTIME = mtime
        return _CACHE
    except Exception:
        return None


def _profile_for_date(d):
    wd = d.weekday()  # Mon=0 .. Fri=4, Sat=5, Sun=6
    if wd == 4:
        return "friday"
    if wd == 5:
        return "saturday"
    return "weekday"


def _parse_hhmm_to_mins(hhmm):
    parts = hhmm.strip().split(":")
    return int(parts[0]) * 60 + int(parts[1])


def get_official_discovery_response(stop_id, date_str=None, time_str=None, nbtimes=6):
    """
    Build a Mobility Cairo compatible stop-stoptimes-discovery JSON dict
    from schedules_official.json.
    """
    db = _load_db()
    if not db:
        return None

    stop_id = str(stop_id)
    stop_data = db.get("stops", {}).get(stop_id)
    if not stop_data:
        return None

    cairo_tz = timezone(timedelta(hours=2))
    now_cairo = datetime.now(cairo_tz)

    if date_str:
        try:
            query_date = datetime.strptime(date_str[:10], "%Y-%m-%d").date()
        except Exception:
            query_date = now_cairo.date()
    else:
        query_date = now_cairo.date()

    if time_str:
        parts = time_str.strip().split(":")
        try:
            qh = int(parts[0])
            qm = int(parts[1]) if len(parts) > 1 else 0
        except Exception:
            qh, qm = now_cairo.hour, now_cairo.minute
    else:
        qh, qm = now_cairo.hour, now_cairo.minute

    # Post-midnight hours (00:00 - 03:59) belong to previous service day's tail
    if qh < 4:
        service_date = query_date - timedelta(days=1)
        target_mins = (qh + 24) * 60 + qm
    else:
        service_date = query_date
        target_mins = qh * 60 + qm

    profile = _profile_for_date(service_date)
    profile_data = stop_data.get(profile) or stop_data.get("weekday") or {}
    service_ids = db.get("meta", {}).get("service_ids", {}).get(profile, {})

    try:
        nb = max(1, min(int(nbtimes), 300))
    except Exception:
        nb = 6

    items = {}
    for key, entries in profile_data.items():
        if key not in LINE_META:
            continue
        meta = LINE_META[key]
        sid = service_ids.get(key, f"official-{profile}")
        picked = []
        for entry in entries:
            hhmm_store, dest = entry[0], entry[1]
            mins = _parse_hhmm_to_mins(hhmm_store)
            if mins >= target_mins:
                if mins >= 1440:
                    disp_date = (service_date + timedelta(days=1)).strftime("%d/%m/%Y")
                    disp_h = (mins // 60) % 24
                else:
                    disp_date = service_date.strftime("%d/%m/%Y")
                    disp_h = mins // 60
                disp_m = mins % 60
                dep_str = f"{disp_date} {disp_h:02d}:{disp_m:02d}"
                picked.append({
                    "ServiceId": sid,
                    "DepTime": dep_str,
                    "ArrTime": dep_str,
                    "tripHeadsign": dest,
                    "to_stop_name": dest,
                    "realTime": None,
                })
                if len(picked) >= nb:
                    break
        items[key] = {
            "ShortName": meta["ShortName"],
            "LongName": meta["LongName"],
            "Direction": meta["Direction"],
            "RouteId": meta["RouteId"],
            "Color": meta["Color"],
            "ColorText": "FFFFFF",
            "Schedule": picked,
        }

    return {
        "infos": {
            "results_date_time": now_cairo.strftime("%d-%m-%Y %H:%M:%S"),
            "source": "official_cache",
            "profile": profile,
            "cache_updated_at": db.get("meta", {}).get("updated_at"),
        },
        "items": items,
    }


def get_official_schedule_list(stop_id, direction_code, network="lrt", date_str=None, time_str=None, nbtimes=6):
    """Convenience helper for the Telegram bot returning the Schedule list for a specific line/direction."""
    resp = get_official_discovery_response(stop_id, date_str=date_str, time_str=time_str, nbtimes=nbtimes)
    if not resp:
        return []
    prefix = "L3-57" if network == "metro" else "LRT-14"
    target_key = f"{prefix}_{direction_code}"
    items = resp.get("items", {})
    if target_key in items:
        return items[target_key].get("Schedule", [])
    for k, v in items.items():
        if k.startswith(prefix) and str(v.get("Direction")) == str(direction_code):
            return v.get("Schedule", [])
    return []
