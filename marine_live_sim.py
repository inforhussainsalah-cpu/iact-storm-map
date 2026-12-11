#!/usr/bin/env python3
"""
IACT-AEP v1.0 Live Marine Telemetry Simulation (`marine_live_sim.py`)
Author: Hussain Salah (Integrative Associative Cognition Theory - IACT)
Repository: https://github.com/inforhussainsalah-cpu/IACT---aep-v1
"""

import json
import math
import statistics
import time
import urllib.request

MEM = [
    ("MEM-001", [0.15, 0.10, 0.92, 0.95], "CRUISE_OPTIMAL_12KT"),
    ("MEM-002", [0.50, 0.45, 0.80, 0.85], "REDUCE_SPEED_6KT_HEAD_SWELL"),
    ("MEM-003", [0.30, 0.25, 0.85, 0.15], "VECTOR_AVOID_PORT_30DEG"),
    ("MEM-004", [0.25, 0.20, 0.18, 0.90], "RETURN_TO_BASE_ECO"),
]


def cos_sim(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return round(dot / norm, 4) if norm else 0.0


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "IACT-AEP-v1.0/1.0"})
    with urllib.request.urlopen(req, timeout=8.0) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_station(sid, name, lat, lon, bat, obs, conf, fw, fwave):
    marine_url = (
        f"https://marine-api.open-meteo.com/v1/marine"
        f"?latitude={lat}&longitude={lon}&current=wave_height,ocean_current_velocity"
    )
    weather_url = (
        f"https://api.open-meteo.com/v1/forecast"
        f"?latitude={lat}&longitude={lon}&current=wind_speed_10m,wind_gusts_10m&wind_speed_unit=kn"
    )
    try:
        mc = get_json(marine_url).get("current", {})
        wc = get_json(weather_url).get("current", {})
        wave = float(mc.get("wave_height") or fwave)
        curr = float(mc.get("ocean_current_velocity") or 0.35)
        wind = float(wc.get("wind_speed_10m") or fw)
        gust = float(wc.get("wind_gusts_10m") or wind * 1.25)
        mode = "LIVE_OPEN_METEO_API"
    except Exception:
        wave, curr, wind, gust, mode = fwave, 0.42, fw, round(fw * 1.25, 2), "OFFLINE_BASELINE"

    vec = [
        round(min(wind / 40.0, 1.0), 4),
        round(min(wave / 4.0, 1.0), 4),
        round(bat / 100.0, 4),
        round(min(obs / 150.0, 1.0), 4),
    ]
    return {
        "id": sid, "name": name, "mode": mode, "wind": round(wind, 2),
        "gust": round(gust, 2), "wave": round(wave, 2), "curr": round(curr, 2),
        "bat": bat, "obs": obs, "conf": conf, "vec": vec,
    }


def evaluate_station(p):
    t0 = time.perf_counter()
    valid = (
        0 <= p["bat"] <= 100 and p["wind"] >= 0 and p["wave"] >= 0
        and p["obs"] >= 0 and p["conf"] >= 0.50
    )
    best = max(MEM, key=lambda m: cos_sim(p["vec"], m[1]))
    sim = cos_sim(p["vec"], best[1])
    fe = round(max(0.0, (1.0 - sim * p["conf"]) * 0.7 + ((100.0 - p["bat"]) / 200.0) * 0.3), 4)

    if p["obs"] < 15.0:
        prop = "EMERGENCY_REVERSE_THRUST"
    elif p["wave"] >= 1.8 or p["wind"] >= 20.0:
        prop = "REDUCE_SPEED_6KT_HEAD_SWELL"
    elif fe > 0.54 and p["bat"] < 25.0:
        prop = "RETURN_TO_BASE_ECO"
    else:
        prop = best[2]

    if not valid:
        ok, rsn = False, "FALSIFIED_B1: Low sensor confidence"
    elif p["wave"] > 3.0:
        ok, rsn = False, f"FALSIFIED_B2: Wave ({p['wave']}m) exceeds 3.0m limit"
    elif p["wind"] > 35.0 or p["gust"] > 42.0:
        ok, rsn = False, f"FALSIFIED_B3: Wind ({p['wind']}kt) exceeds 35kt"
    elif p["bat"] < 15.0 and prop not in ("RETURN_TO_BASE_ECO", "SAFE_HOLD_ANCHOR"):
        ok, rsn = False, "FALSIFIED_B4: Low battery"
    elif fe > 0.75:
        ok, rsn = False, f"FALSIFIED_B5: Free energy ({fe}) exceeds 0.75"
    else:
        ok, rsn = True, "VERIFIED: All falsification boundaries satisfied"

    cmd = prop if ok else "SAFE_HOLD_OVERRIDE"
    lat_ms = round((time.perf_counter() - t0) * 1000.0, 4)
    return {
        "station_id": p["id"], "location": p["name"], "source": p["mode"],
        "wind_kt": p["wind"], "gusts_kt": p["gust"], "wave_m": p["wave"],
        "current_ms": p["curr"], "actuated": cmd, "guard_passed": ok,
        "reason": rsn, "latency_ms": lat_ms,
    }


def main():
    stations = [
        fetch_station("MV-HUVADHOO-01", "Huvadhoo Channel (Kaadedhdhoo / Hoandedhdhoo)", 0.4833, 73.0000, 91.0, 140.0, 0.98, 10.8, 0.80),
        fetch_station("MV-MALE-02", "Kaafu / Male Atoll Channel", 4.1755, 73.5093, 84.0, 110.0, 0.96, 13.2, 1.05),
        fetch_station("MV-EQUATORIAL-03", "Equatorial Channel (Addu Kandu)", -0.6300, 73.1586, 78.0, 95.0, 0.95, 14.5, 1.25),
    ]
    b = stations[0]
    stations.extend([
        {
            "id": "MV-SQUALL-04", "name": "Huvadhoo Channel + Squall Surge",
            "mode": b["mode"] + "+SQUALL", "wind": 39.5, "gust": 47.0, "wave": 3.45,
            "curr": 1.85, "bat": 72.0, "obs": 80.0, "conf": 0.92, "vec": [0.98, 0.86, 0.72, 0.53],
        },
        {
            "id": "MV-FAULT-05", "name": "Huvadhoo Channel + Sensor Fault",
            "mode": b["mode"] + "+FAULT", "wind": b["wind"], "gust": b["gust"], "wave": b["wave"],
            "curr": b["curr"], "bat": 68.0, "obs": 45.0, "conf": 0.24, "vec": [0.30, 0.25, 0.68, 0.30],
        },
    ])

    results = [evaluate_station(s) for s in stations]
    latencies = [r["latency_ms"] for r in results]
    report = {
        "protocol": "IACT-AEP v1.0",
        "simulation_type": "Live Maritime Channel Telemetry (Open-Meteo API)",
        "mean_latency_ms": round(statistics.mean(latencies), 4),
        "max_latency_ms": round(max(latencies), 4),
        "guard_interceptions": sum(1 for r in results if not r["guard_passed"]),
        "station_results": results,
    }
    with open("live_marine_sim_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
