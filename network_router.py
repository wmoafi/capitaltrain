#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Unified 4-Line Cairo Transit Router (LRT + Metro Line 3 + Metro Line 1 + Metro Line 2)
Uses Dijkstra shortest-path routing with transfer penalties, exact Mobility Cairo
schedules from official_schedule_provider for LRT & Line 3, and official headway/
operating-hours calculation for Lines 1 & 2.
"""

import json
import heapq
import os
from datetime import datetime, timedelta, timezone

import official_schedule_provider

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Line definitions with official metadata
LINES_META = {
    "lrt": {
        "name": "قطار العاصمة الكهربائي",
        "short": "قطار العاصمة",
        "color": "#0284c7",
        "icon": "🚆",
        "has_exact_schedule": True,
        "headway_mins": 10,
        "first_dep_mins": 6 * 60,        # 06:00
        "last_dep_mins": 23 * 60 + 40,   # 23:40
    },
    "m3": {
        "name": "مترو الخط الثالث الأخضر",
        "short": "الخط الثالث الأخضر",
        "color": "#059669",
        "icon": "🚇",
        "has_exact_schedule": True,
        "headway_mins": 5,
        "first_dep_mins": 5 * 60 + 15,   # 05:15
        "last_dep_mins": 24 * 60,        # 00:00
    },
    "m1": {
        "name": "مترو الخط الأول (حلوان - المرج الجديدة)",
        "short": "الخط الأول",
        "color": "#2563eb",
        "icon": "🔵",
        "has_exact_schedule": False,
        "headway_mins": 4,
        "first_dep_mins": 5 * 60 + 15,   # 05:15
        "last_dep_mins": 23 * 60 + 40,   # 23:40
    },
    "m2": {
        "name": "مترو الخط الثاني (شبرا الخيمة - المنيب)",
        "short": "الخط الثاني",
        "color": "#dc2626",
        "icon": "🔴",
        "has_exact_schedule": False,
        "headway_mins": 3,
        "first_dep_mins": 5 * 60 + 15,   # 05:15
        "last_dep_mins": 23 * 60 + 55,   # 23:55 (Mounib 00:05)
    },
}

# Station lists in exact topological order (for each branch)
# IDs for LRT & M3 match Mobility Cairo official stop IDs!
LRT_MAIN = [
    ("139886", "عدلي منصور", 0),
    ("139912", "العبور", 4),
    ("139896", "المستقبل", 8),
    ("139920", "الشروق", 13),
    ("139910", "هليوبوليس الجديدة", 18),
    ("139892", "بـــدر", 24),
]
LRT_CAPITAL = [
    ("139892", "بـــدر", 24),
    ("139916", "الروبيكي", 29),
    ("139898", "حدائق العاصمة", 34),
    ("139888", "مطار العاصمة", 39),
    ("139885", "مدينة الفنون والثقافة", 44),
]
LRT_TENTH = [
    ("139892", "بـــدر", 24),
    ("139904", "المنطقة الصناعية", 30),
    ("139907", "مدينة المعرفة", 36),
]

M3_MAIN = [
    ("139886", "عدلي منصور", 0),
    ("139913", "الهايكستب", 2),
    ("139911", "عمر بن الخطاب", 4),
    ("139914", "قباء", 6),
    ("139901", "هشام بركات", 8),
    ("139915", "النزهة", 10),
    ("139919", "نادي الشمس", 13),
    ("139889", "ألف مسكن", 15),
    ("139900", "ميدان هليوبوليس", 17),
    ("139899", "هارون", 19),
    ("139887", "الأهرام", 21),
    ("139905", "كلية البنات", 23),
    ("139921", "الاستاد", 25),
    ("139893", "أرض المعارض", 27),
    ("139883", "العباسية", 30),
    ("139884", "عبده باشا", 32),
    ("139897", "الجيش", 34),
    ("139891", "باب الشعرية", 36),
    ("139890", "العتبة", 38),
    ("139909", "جمال عبد الناصر", 41),
    ("139908", "ماسبيرو", 43),
    ("139918", "صفاء حجازي (الزمالك)", 46),
    ("139906", "الكيت كات", 49),
]
M3_ROD = [
    ("139906", "الكيت كات", 49),
    ("139922", "السودان", 52),
    ("139903", "إمبابة", 54),
    ("139895", "البوهي", 57),
    ("139894", "القومية العربية", 59),
    ("139902", "الطريق الدائري", 62),
    ("139917", "محور روض الفرج", 65),
]
M3_CAIRO_UNIV = [
    ("139906", "الكيت كات", 49),
    ("139999", "التوفيقية", 52),
    ("140001", "وادي النيل", 55),
    ("139998", "جامعة الدول العربية", 57),
    ("139997", "بولاق الدكرور", 60),
    ("140000", "جامعة القاهرة", 63),
]

# Cairo Metro Line 1 (Helwan -> New El-Marg), 35 stations, ~2.1 mins avg per hop (~72 mins end-to-end)
M1_STATIONS = [
    ("M1_01", "حلوان"),
    ("M1_02", "عين حلوان"),
    ("M1_03", "جامعة حلوان"),
    ("M1_04", "وادي حوف"),
    ("M1_05", "حدائق حلوان"),
    ("M1_06", "المعصرة"),
    ("M1_07", "طرة الأسمنت"),
    ("M1_08", "كوتسيكا"),
    ("M1_09", "طرة البلد"),
    ("M1_10", "ثكنات المعادي"),
    ("M1_11", "المعادي"),
    ("M1_12", "حدائق المعادي"),
    ("M1_13", "دار السلام"),
    ("M1_14", "الزهراء"),
    ("M1_15", "مار جرجس"),
    ("M1_16", "الملك الصالح"),
    ("M1_17", "السيدة زينب"),
    ("M1_18", "سعد زغلول"),
    ("M1_19", "أنور السادات"),
    ("M1_20", "جمال عبد الناصر"),
    ("M1_21", "أحمد عرابي"),
    ("M1_22", "الشهداء"),
    ("M1_23", "غمرة"),
    ("M1_24", "الدمرداش"),
    ("M1_25", "منشية الصدر"),
    ("M1_26", "كوبري القبة"),
    ("M1_27", "حمامات القبة"),
    ("M1_28", "سراي القبة"),
    ("M1_29", "حدائق الزيتون"),
    ("M1_30", "حلمية الزيتون"),
    ("M1_31", "المطرية"),
    ("M1_32", "عين شمس"),
    ("M1_33", "عزبة النخل"),
    ("M1_34", "المرج"),
    ("M1_35", "المرج الجديدة"),
]

# Cairo Metro Line 2 (Shubra El-Kheima -> El-Mounib), 20 stations, ~2.0 mins avg per hop (~38 mins end-to-end)
M2_STATIONS = [
    ("M2_01", "شبرا الخيمة"),
    ("M2_02", "كلية الزراعة"),
    ("M2_03", "المظلات"),
    ("M2_04", "الخلفاوي"),
    ("M2_05", "سانت تريزا"),
    ("M2_06", "روض الفرج"),
    ("M2_07", "مسرة"),
    ("M2_08", "الشهداء"),
    ("M2_09", "العتبة"),
    ("M2_10", "محمد نجيب"),
    ("M2_11", "أنور السادات"),
    ("M2_12", "الأوبرا"),
    ("M2_13", "الدقي"),
    ("M2_14", "البحوث"),
    ("M2_15", "جامعة القاهرة"),
    ("M2_16", "فيصل"),
    ("M2_17", "الجيزة"),
    ("M2_18", "أم المصريين"),
    ("M2_19", "ساقية مكي"),
    ("M2_20", "المنيب"),
]

# Official interchange station pairs: (lineA, stopIdA, lineB, stopIdB, walk_mins)
INTERCHANGES = [
    ("lrt", "139886", "m3", "139886", 5),   # عدلي منصور
    ("m3", "139909", "m1", "M1_20", 4),     # جمال عبد الناصر
    ("m3", "139890", "m2", "M2_09", 4),     # العتبة
    ("m3", "140000", "m2", "M2_15", 4),     # جامعة القاهرة
    ("m1", "M1_19", "m2", "M2_11", 4),      # أنور السادات
    ("m1", "M1_22", "m2", "M2_08", 4),      # الشهداء
]

# Canonical station catalog for UI (deduplicated by name, preferring LRT/M3 stop ids for direct lookup)
_GRAPH = {}
_NODE_NAMES = {}
_NODE_POS = {}  # (line, stop_id) -> linear order index for direction labeling
_STATION_INDEX = {}  # canonical_id -> {"id", "name", "line", "lines", "nodes": [(line, stop_id)]}


def _add_edge(u, v, minutes, is_transfer=False):
    _GRAPH.setdefault(u, []).append((v, minutes, is_transfer))
    _GRAPH.setdefault(v, []).append((u, minutes, is_transfer))


def _build_graph():
    def register_branch(line, branch, offset_pos=0):
        for idx, (sid, name, cum_min) in enumerate(branch):
            node = (line, sid)
            _NODE_NAMES[node] = name
            _NODE_POS.setdefault(node, offset_pos + idx)
            if idx > 0:
                prev_sid, _, prev_min = branch[idx - 1]
                dt = max(1, cum_min - prev_min)
                _add_edge((line, prev_sid), node, dt, False)

    register_branch("lrt", LRT_MAIN, 0)
    register_branch("lrt", LRT_CAPITAL, 5)
    register_branch("lrt", LRT_TENTH, 10)

    register_branch("m3", M3_MAIN, 0)
    register_branch("m3", M3_ROD, 22)
    register_branch("m3", M3_CAIRO_UNIV, 30)

    # M1 uniform 2 mins between consecutive stops
    for idx, (sid, name) in enumerate(M1_STATIONS):
        node = ("m1", sid)
        _NODE_NAMES[node] = name
        _NODE_POS[node] = idx
        if idx > 0:
            prev_sid, _ = M1_STATIONS[idx - 1]
            _add_edge(("m1", prev_sid), node, 2, False)

    # M2 uniform 2 mins between consecutive stops
    for idx, (sid, name) in enumerate(M2_STATIONS):
        node = ("m2", sid)
        _NODE_NAMES[node] = name
        _NODE_POS[node] = idx
        if idx > 0:
            prev_sid, _ = M2_STATIONS[idx - 1]
            _add_edge(("m2", prev_sid), node, 2, False)

    # Interchanges
    for l1, s1, l2, s2, walk in INTERCHANGES:
        _add_edge((l1, s1), (l2, s2), walk, True)

    # Build canonical catalog grouped by station name
    for (line, sid), name in _NODE_NAMES.items():
        # Prefer LRT/M3 numeric Mobility Cairo id when available
        cid = name
        if cid not in _STATION_INDEX:
            _STATION_INDEX[cid] = {
                "id": sid,
                "name": name,
                "primary_line": line,
                "lines": [line],
                "nodes": [(line, sid)],
            }
        else:
            entry = _STATION_INDEX[cid]
            if line not in entry["lines"]:
                entry["lines"].append(line)
            if (line, sid) not in entry["nodes"]:
                entry["nodes"].append((line, sid))


_build_graph()


def get_stations_catalog():
    """Return all unique stations across the 4 lines grouped by line for dropdowns."""
    by_line = {"lrt": [], "m3": [], "m1": [], "m2": []}
    seen = set()

    def push(line, sid, name):
        key = (line, sid)
        if key in seen:
            return
        seen.add(key)
        lines = _STATION_INDEX[name]["lines"] if name in _STATION_INDEX else [line]
        by_line[line].append({
            "id": f"{line}:{sid}",
            "stop_id": sid,
            "name": name,
            "line": line,
            "interchange": len(lines) > 1,
            "lines": lines,
        })

    for sid, name, _ in LRT_MAIN + LRT_CAPITAL[1:] + LRT_TENTH[1:]:
        push("lrt", sid, name)
    for sid, name, _ in M3_MAIN + M3_ROD[1:] + M3_CAIRO_UNIV[1:]:
        push("m3", sid, name)
    for sid, name in M1_STATIONS:
        push("m1", sid, name)
    for sid, name in M2_STATIONS:
        push("m2", sid, name)

    return {"lines": LINES_META, "stations": by_line}


def _parse_station_ref(ref):
    """Accept 'line:stop_id', bare stop_id, or Arabic station name. Returns list of candidate (line, stop_id) nodes."""
    if not ref:
        return []
    ref = str(ref).strip()
    if ":" in ref:
        line, sid = ref.split(":", 1)
        node = (line, sid)
        if node in _GRAPH:
            return [node]
    # Check by Arabic name
    if ref in _STATION_INDEX:
        return list(_STATION_INDEX[ref]["nodes"])
    # Check by bare stop_id
    matches = [n for n in _GRAPH.keys() if n[1] == ref]
    if matches:
        return matches
    return []


def _format_12h(total_mins):
    norm = int(total_mins) % 1440
    h = norm // 60
    m = norm % 60
    period = "ص" if h < 12 else "م"
    h12 = h % 12 or 12
    return f"{h12:02d}:{m:02d} {period}"


def _deduce_direction_label(line, first_sid, last_sid):
    if line == "lrt":
        lrt_order = {sid: idx for idx, (sid, _, _) in enumerate(LRT_MAIN)}
        if first_sid in lrt_order and last_sid in lrt_order:
            return ("1", "اتجاه عدلي منصور") if lrt_order[last_sid] < lrt_order[first_sid] else ("0", "اتجاه بدر / العاصمة")
        if last_sid == "139886" or first_sid in ("139916", "139898", "139888", "139885", "139904", "139907"):
            if last_sid in lrt_order or last_sid == "139892":
                return ("1", "اتجاه عدلي منصور")
        if last_sid in ("139904", "139907"):
            return ("0", "اتجاه مدينة المعرفة")
        return ("0", "اتجاه مدينة الفنون والثقافة")

    if line == "m3":
        p1 = _NODE_POS.get(("m3", first_sid), 0)
        p2 = _NODE_POS.get(("m3", last_sid), 0)
        if p2 < p1:
            return ("1", "اتجاه عدلي منصور")
        if last_sid in ("139999", "140001", "139998", "139997", "140000"):
            return ("0", "اتجاه جامعة القاهرة")
        return ("0", "اتجاه محور روض الفرج")

    if line == "m1":
        p1 = _NODE_POS.get(("m1", first_sid), 0)
        p2 = _NODE_POS.get(("m1", last_sid), 0)
        return ("1", "اتجاه المرج الجديدة") if p2 > p1 else ("0", "اتجاه حلوان")

    if line == "m2":
        p1 = _NODE_POS.get(("m2", first_sid), 0)
        p2 = _NODE_POS.get(("m2", last_sid), 0)
        return ("1", "اتجاه المنيب") if p2 > p1 else ("0", "اتجاه شبرا الخيمة")

    return ("0", "")


def _metro_fare(stops):
    if stops <= 0:
        return 0
    if stops <= 9:
        return 8
    if stops <= 16:
        return 10
    if stops <= 23:
        return 15
    return 20


def _lrt_fare(stops):
    if stops <= 0:
        return 0
    if stops <= 3:
        return 10
    if stops <= 7:
        return 15
    return 20


def find_shortest_path(origin_ref, dest_ref):
    starts = _parse_station_ref(origin_ref)
    goals = set(_parse_station_ref(dest_ref))
    if not starts or not goals:
        return None
    # Check same station
    start_names = {_NODE_NAMES[s] for s in starts}
    goal_names = {_NODE_NAMES[g] for g in goals}
    if start_names & goal_names:
        return {"same_station": True, "station_name": list(start_names & goal_names)[0]}

    # Dijkstra with small extra penalty per transfer to avoid unnecessary switching
    TRANSFER_PENALTY = 4
    pq = []
    best_cost = {}
    prev = {}

    for s in starts:
        heapq.heappush(pq, (0, s))
        best_cost[s] = 0

    end_node = None
    while pq:
        cost, u = heapq.heappop(pq)
        if cost > best_cost.get(u, 10**9):
            continue
        if u in goals:
            end_node = u
            break
        for v, mins, is_tx in _GRAPH.get(u, []):
            nc = cost + mins + (TRANSFER_PENALTY if is_tx else 0)
            if nc < best_cost.get(v, 10**9):
                best_cost[v] = nc
                prev[v] = (u, mins, is_tx)
                heapq.heappush(pq, (nc, v))

    if not end_node:
        return None

    # Reconstruct path
    path = []
    cur = end_node
    while cur in prev:
        u, mins, is_tx = prev[cur]
        path.append((u, cur, mins, is_tx))
        cur = u
    path.reverse()

    # Group into continuous legs per line
    legs = []
    cur_leg = None
    for u, v, mins, is_tx in path:
        if is_tx:
            if cur_leg:
                cur_leg["transfer_after_mins"] = mins
                cur_leg["transfer_at"] = _NODE_NAMES[u]
                cur_leg["transfer_to_line"] = v[0]
            continue
        line = u[0]
        if cur_leg is None or cur_leg["line"] != line:
            cur_leg = {
                "line": line,
                "stops": [u[1]],
                "stop_names": [_NODE_NAMES[u]],
                "ride_mins": 0,
                "transfer_after_mins": 0,
                "transfer_at": None,
                "transfer_to_line": None,
            }
            legs.append(cur_leg)
        cur_leg["stops"].append(v[1])
        cur_leg["stop_names"].append(_NODE_NAMES[v])
        cur_leg["ride_mins"] += mins

    return {"same_station": False, "legs": legs}


def plan_journey(origin_ref, dest_ref, date_str=None, time_str=None):
    """
    Plan a complete multi-line journey with exact schedules for LRT/Line 3
    and headway-based timing for Lines 1 & 2, plus unified ticket pricing.
    """
    res = find_shortest_path(origin_ref, dest_ref)
    if not res:
        return {"error": "تعذر العثور على مسار بين المحطتين المحددتين."}
    if res.get("same_station"):
        return {"error": f"محطة القيام هي نفسها محطة الوصول ({res['station_name']})."}

    cairo_tz = timezone(timedelta(hours=2))
    now_cairo = datetime.now(cairo_tz)
    if not date_str:
        date_str = now_cairo.strftime("%Y-%m-%d")
    if time_str and ":" in time_str:
        p = time_str.strip().split(":")
        cur_mins = int(p[0]) * 60 + int(p[1])
    else:
        cur_mins = now_cairo.hour * 60 + now_cairo.minute

    # Handle closed hours (01:00 - 05:15) honestly: snap to next morning's first trains
    service_closed_now = False
    if 1 * 60 <= cur_mins < 5 * 60 + 15:
        service_closed_now = True
    elif cur_mins < 1 * 60:
        # 00:00 - 00:59 is late-night continuation of previous service day
        cur_mins += 24 * 60

    journey_start_mins = cur_mins
    enriched_legs = []
    warnings = []
    if service_closed_now:
        warnings.append("🌙 الخدمة متوقفة حالياً — تم حساب الرحلة على أول قطارات التشغيل اليوم (05:15 ص للمترو / 06:00 ص لقطار العاصمة).")
    metro_stops_total = 0
    lrt_stops_total = 0

    for idx, leg in enumerate(res["legs"]):
        line = leg["line"]
        meta = LINES_META[line]
        from_sid = leg["stops"][0]
        to_sid = leg["stops"][-1]
        from_name = leg["stop_names"][0]
        to_name = leg["stop_names"][-1]
        hop_count = max(1, len(leg["stops"]) - 1)
        dir_code, dir_label = _deduce_direction_label(line, from_sid, to_sid)

        if line == "lrt":
            lrt_stops_total += hop_count
        else:
            metro_stops_total += hop_count

        ready_mins = cur_mins
        dep_mins = None
        next_dep_mins = None
        schedule_source = "headway"
        train_headsign = dir_label

        if meta["has_exact_schedule"]:
            qh = (ready_mins // 60) % 24
            qm = ready_mins % 60
            net_key = "metro" if line == "m3" else "lrt"
            sched = official_schedule_provider.get_official_schedule_list(
                from_sid, dir_code, network=net_key,
                date_str=date_str, time_str=f"{qh:02d}:{qm:02d}:00", nbtimes=6
            )
            parsed = []
            for s in sched:
                dep_raw = s.get("DepTime", "")
                hhmm = dep_raw.split(" ")[1] if " " in dep_raw else dep_raw
                if ":" in hhmm:
                    hp = hhmm.split(":")
                    tm = int(hp[0]) * 60 + int(hp[1])
                    if s.get("nextServiceDay"):
                        # Train is next morning (e.g. 05:15 or 06:00)
                        if tm < ready_mins:
                            tm += 1440
                    elif tm < ready_mins - 120:
                        tm += 1440
                    if tm >= ready_mins:
                        parsed.append((tm, s.get("to_stop_name") or dir_label, bool(s.get("nextServiceDay"))))
            parsed.sort(key=lambda x: x[0])
            if parsed:
                dep_mins, train_headsign, is_next_day = parsed[0]
                if len(parsed) > 1:
                    next_dep_mins = parsed[1][0]
                schedule_source = "official_exact"
                if is_next_day and not service_closed_now:
                    warnings.append(
                        f"🌙 لا توجد رحلات متبقية الآن على {meta['short']} من {from_name} — تم حساب أول قطار اليوم ({_format_12h(dep_mins)})."
                    )

        if dep_mins is None:
            # Official headway-based calculation (Lines 1 & 2, or outside exact schedule cache)
            headway = meta["headway_mins"]
            first_m = meta["first_dep_mins"]
            last_m = meta["last_dep_mins"]
            if ready_mins > last_m:
                # Snap to next morning's first train instead of inventing fake late-night trains!
                warnings.append(
                    f"🌙 وقت وصولك لمحطة {from_name} ({_format_12h(ready_mins)}) بعد آخر قطار لـ {meta['short']} ({_format_12h(last_m)}) — أول قطار اليوم التالي الساعة {_format_12h(first_m)}."
                )
                dep_mins = first_m + 1440
                next_dep_mins = dep_mins + headway
            elif ready_mins < first_m:
                if not service_closed_now:
                    warnings.append(
                        f"ℹ️ أول قطار لـ {meta['short']} يتحرك الساعة {_format_12h(first_m)}."
                    )
                dep_mins = first_m
                next_dep_mins = dep_mins + headway
            else:
                # Average half-headway wait (rounded nicely, min 1 min)
                dep_mins = ready_mins + max(1, (headway + 1) // 2)
                next_dep_mins = dep_mins + headway

        arr_mins = dep_mins + leg["ride_mins"]
        wait_mins = max(0, dep_mins - ready_mins)
        tx_mins = leg["transfer_after_mins"]

        enriched_legs.append({
            "step": idx + 1,
            "line": line,
            "line_name": meta["name"],
            "line_short": meta["short"],
            "line_color": meta["color"],
            "line_icon": meta["icon"],
            "from_id": from_sid,
            "from_name": from_name,
            "to_id": to_sid,
            "to_name": to_name,
            "direction_label": dir_label,
            "headsign": train_headsign,
            "stop_count": hop_count,
            "stop_names": leg["stop_names"],
            "ready_time": _format_12h(ready_mins),
            "dep_time": _format_12h(dep_mins),
            "dep_mins": dep_mins % 1440,
            "arr_time": _format_12h(arr_mins),
            "arr_mins": arr_mins % 1440,
            "wait_mins": wait_mins,
            "ride_mins": leg["ride_mins"],
            "next_dep_time": _format_12h(next_dep_mins) if next_dep_mins is not None else None,
            "schedule_source": schedule_source,
            "source_label": "جدول رسمي بالدقيقة" if schedule_source == "official_exact" else f"تقاطر رسمي (~{meta['headway_mins']} د)",
            "transfer_after_mins": tx_mins,
            "transfer_at": leg["transfer_at"],
            "transfer_to_line_name": LINES_META[leg["transfer_to_line"]]["short"] if leg["transfer_to_line"] else None,
        })

        cur_mins = arr_mins + tx_mins

    final_arr_mins = enriched_legs[-1]["arr_mins"]
    total_trip_mins = (enriched_legs[-1]["dep_mins"] + enriched_legs[-1]["ride_mins"]) - (journey_start_mins % 1440)
    if total_trip_mins < 0:
        total_trip_mins += 1440

    metro_fare = _metro_fare(metro_stops_total)
    lrt_fare = _lrt_fare(lrt_stops_total)

    return {
        "origin_name": enriched_legs[0]["from_name"],
        "dest_name": enriched_legs[-1]["to_name"],
        "start_time": _format_12h(journey_start_mins),
        "dep_time": enriched_legs[0]["dep_time"],
        "final_arrival": enriched_legs[-1]["arr_time"],
        "total_mins": total_trip_mins,
        "total_stops": metro_stops_total + lrt_stops_total,
        "metro_stops": metro_stops_total,
        "lrt_stops": lrt_stops_total,
        "transfers_count": max(0, len(enriched_legs) - 1),
        "fare": {
            "metro_egp": metro_fare,
            "lrt_egp": lrt_fare,
            "total_egp": metro_fare + lrt_fare,
        },
        "legs": enriched_legs,
        "warnings": warnings,
    }


if __name__ == "__main__":
    # Quick sanity check
    for o, d in [("الشروق", "حلوان"), ("الشروق", "شبرا الخيمة"), ("حلوان", "الشروق"), ("المنيب", "مدينة الفنون والثقافة")]:
        r = plan_journey(o, d, date_str="2026-12-20", time_str="08:00")
        print(f"\n=== {o} -> {d} ({r.get('total_mins')} min | {r.get('fare', {}).get('total_egp')} EGP | {r.get('transfers_count')} transfers) ===")
        for l in r.get("legs", []):
            print(f"  {l['step']}. [{l['line_short']}] {l['from_name']} ({l['dep_time']}) -> {l['to_name']} ({l['arr_time']}) | {l['stop_count']} stops | {l['ride_mins']}m | {l['source_label']}")
