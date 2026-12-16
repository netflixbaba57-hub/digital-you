"""Prayer / weather / news for the daily briefing — free APIs, no key.
Weather: Open-Meteo. Prayer: Aladhan. News: public RSS headlines.
Location is a per-user setting (city + lat/lon). Fails soft offline."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

import httpx

from database.db import get_connection, init_db
from services.auth_users import current_user_id

DEFAULT_LOCATION = {"city": "Lahore", "lat": 31.5497, "lon": 74.3436}


def get_setting(key: str, default: str = "") -> str:
    init_db()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT value FROM user_settings WHERE user_id = ? AND key = ?",
            (current_user_id.get(), key)).fetchone()
    return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    init_db()
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO user_settings (user_id, key, value) VALUES (?, ?, ?)"
            " ON CONFLICT(user_id, key) DO UPDATE SET value = excluded.value",
            (current_user_id.get(), key, value))
        conn.commit()


def location() -> dict:
    try:
        return {"city": get_setting("city", DEFAULT_LOCATION["city"]),
                "lat": float(get_setting("lat", str(DEFAULT_LOCATION["lat"]))),
                "lon": float(get_setting("lon", str(DEFAULT_LOCATION["lon"])))}
    except ValueError:
        return dict(DEFAULT_LOCATION)


def weather() -> dict | None:
    loc = location()
    try:
        r = httpx.get("https://api.open-meteo.com/v1/forecast", timeout=10,
                      params={"latitude": loc["lat"], "longitude": loc["lon"],
                              "current": "temperature_2m,relative_humidity_2m,weather_code",
                              "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                              "timezone": "Asia/Karachi", "forecast_days": 1})
        data = r.json()
        cur, daily = data.get("current", {}), data.get("daily", {})
        return {"city": loc["city"], "temp": cur.get("temperature_2m"),
                "humidity": cur.get("relative_humidity_2m"),
                "max": (daily.get("temperature_2m_max") or [None])[0],
                "min": (daily.get("temperature_2m_min") or [None])[0],
                "rain_chance": (daily.get("precipitation_probability_max") or [None])[0]}
    except Exception:
        return None


def prayer_times() -> dict | None:
    loc = location()
    try:
        r = httpx.get("https://api.aladhan.com/v1/timings", timeout=10,
                      params={"latitude": loc["lat"], "longitude": loc["lon"],
                              "method": 1})  # Karachi method
        timings = r.json()["data"]["timings"]
        return {k: timings[k] for k in
                ("Fajr", "Sunrise", "Dhuhr", "Asr", "Maghrib", "Isha")
                if k in timings}
    except Exception:
        return None


def news(limit: int = 5) -> list[dict]:
    for url in ("https://feeds.bbci.co.uk/news/world/rss.xml",
                "https://www.geo.tv/rss/1/1"):
        try:
            r = httpx.get(url, timeout=10,
                          headers={"User-Agent": "DigitalYou/1.3"})
            root = ET.fromstring(r.content)
            items = []
            for item in root.iter("item"):
                title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                if title:
                    items.append({"title": title, "url": link})
                if len(items) >= limit:
                    break
            if items:
                return items
        except Exception:
            continue
    return []


def briefing_extra_markdown() -> str:
    loc = location()
    parts: list[str] = []
    w = weather()
    if w:
        parts.append(f"## Weather — {w['city']}\n\n"
                     f"- **Now:** {w['temp']}°C, humidity {w['humidity']}%\n"
                     f"- **Today:** {w['min']}°C to {w['max']}°C, "
                     f"rain chance {w['rain_chance']}%")
    p = prayer_times()
    if p:
        parts.append("## Prayer times\n\n" +
                     "\n".join(f"- **{k}:** {v}" for k, v in p.items()))
    headlines = news()
    if headlines:
        parts.append("## News headlines\n\n" + "\n".join(
            f"- [{h['title']}]({h['url']})" if h["url"] else f"- {h['title']}"
            for h in headlines))
    if not parts:
        parts.append("_Weather/prayer/news need internet; showing local briefing only._")
    return "\n\n".join(parts)


_CITY_COORDS = {
    "lahore": (31.5497, 74.3436), "karachi": (24.8608, 67.0011),
    "islamabad": (33.7294, 73.0931), "rawalpindi": (33.5651, 73.0169),
    "faisalabad": (31.4504, 73.1350), "multan": (30.1575, 71.5249),
    "peshawar": (34.0151, 71.5249), "quetta": (30.1798, 66.9750),
    "gujranwala": (32.1877, 74.1945), "sialkot": (32.4945, 74.5229),
}


def set_city(city: str) -> dict | None:
    coords = _CITY_COORDS.get(city.strip().lower())
    if not coords:
        return None
    set_setting("city", city.strip().title())
    set_setting("lat", str(coords[0]))
    set_setting("lon", str(coords[1]))
    return location()
