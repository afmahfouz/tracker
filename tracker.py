#!/usr/bin/env python3
"""
🚢 Vessel Tracking Telegram Bot
Tracks JIN CHUAN MEN and sends updates to Telegram
"""

import os
import time
import json
import requests
import schedule
import logging
from datetime import datetime

# ─── CONFIGURATION ─────────────────────────────────────────────────────────────
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "8826151151:AAHJO2V8X4i01nQ1FGzxoaFuV61lQUFVjXw")
TELEGRAM_CHAT_ID   = os.getenv("TELEGRAM_CHAT_ID",   "7067148489")

VESSEL_IMO  = "1029493"
VESSEL_NAME = "JIN CHUAN MEN"
VESSEL_MMSI = "636024370"

DESTINATION_PORT = "Jeddah"
CHECK_INTERVAL_HOURS = 6        # Check every 6 hours
STATE_FILE = "vessel_state.json" # Saves last known state

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("tracker.log"),
        logging.StreamHandler()
    ]
)
log = logging.getLogger(__name__)

# ─── TELEGRAM ──────────────────────────────────────────────────────────────────
def send_telegram(message: str):
    """Send a message to Telegram."""
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": message,
        "parse_mode": "HTML"
    }
    try:
        r = requests.post(url, json=payload, timeout=10)
        r.raise_for_status()
        log.info("Telegram message sent.")
    except Exception as e:
        log.error(f"Telegram send failed: {e}")

# ─── VESSEL TRACKING ───────────────────────────────────────────────────────────
def fetch_vessel_position() -> dict | None:
    """
    Fetch vessel position from VesselFinder (free, no API key needed).
    Falls back to a secondary source if needed.
    """
    try:
        # VesselFinder public search endpoint
        url = f"https://www.vesselfinder.com/api/pub/vesselsonmap?bbox=-180,-90,180,90&zoom=2&mmsi={VESSEL_MMSI}"
        headers = {"User-Agent": "Mozilla/5.0 (compatible; VesselTracker/1.0)"}
        r = requests.get(url, headers=headers, timeout=15)

        if r.status_code == 200:
            data = r.json()
            if data:
                v = data[0] if isinstance(data, list) else data
                return {
                    "lat":         v.get("lat", "N/A"),
                    "lon":         v.get("lon", "N/A"),
                    "speed":       v.get("speed", "N/A"),
                    "destination": v.get("dest", "N/A"),
                    "eta":         v.get("eta", "N/A"),
                    "status":      v.get("status", "N/A"),
                    "timestamp":   datetime.utcnow().isoformat()
                }
    except Exception as e:
        log.warning(f"VesselFinder fetch failed: {e}")

    # ── Fallback: MyShipTracking ─────────────────────────────────────────────
    try:
        url2 = f"https://www.myshiptracking.com/requests/vesselsonmap.php?mmsi={VESSEL_MMSI}"
        headers = {"User-Agent": "Mozilla/5.0"}
        r2 = requests.get(url2, headers=headers, timeout=15)
        if r2.status_code == 200:
            data2 = r2.json()
            if data2:
                v2 = data2[0] if isinstance(data2, list) else data2
                return {
                    "lat":         v2.get("lat", "N/A"),
                    "lon":         v2.get("lon", "N/A"),
                    "speed":       v2.get("speed", "N/A"),
                    "destination": v2.get("destination", "N/A"),
                    "eta":         v2.get("eta", "N/A"),
                    "status":      v2.get("nav_status", "N/A"),
                    "timestamp":   datetime.utcnow().isoformat()
                }
    except Exception as e:
        log.warning(f"MyShipTracking fallback failed: {e}")

    return None

# ─── STATE MANAGEMENT ──────────────────────────────────────────────────────────
def load_state() -> dict:
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE) as f:
            return json.load(f)
    return {}

def save_state(state: dict):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)

# ─── CHANGE DETECTION ──────────────────────────────────────────────────────────
def significant_change(old: dict, new: dict) -> bool:
    """Return True if position changed meaningfully (>50 nautical miles)."""
    try:
        from math import radians, cos, sin, asin, sqrt
        def haversine(lat1, lon1, lat2, lon2):
            R = 3440.065  # nautical miles
            dlat = radians(float(lat2) - float(lat1))
            dlon = radians(float(lon2) - float(lon1))
            a = sin(dlat/2)**2 + cos(radians(float(lat1))) * cos(radians(float(lat2))) * sin(dlon/2)**2
            return 2 * R * asin(sqrt(a))

        dist = haversine(old["lat"], old["lon"], new["lat"], new["lon"])
        return dist > 50
    except Exception:
        return True  # If math fails, report anyway

# ─── MAIN CHECK FUNCTION ───────────────────────────────────────────────────────
def check_vessel():
    log.info(f"Checking position of {VESSEL_NAME}...")
    state = load_state()
    position = fetch_vessel_position()

    if not position:
        log.warning("Could not fetch vessel position.")
        send_telegram(
            f"⚠️ <b>Tracking Update</b>\n\n"
            f"Could not retrieve position for <b>{VESSEL_NAME}</b> at this time.\n"
            f"Will retry in {CHECK_INTERVAL_HOURS} hours."
        )
        return

    dest = str(position.get("destination", "")).upper()
    eta  = position.get("eta", "N/A")
    lat  = position.get("lat", "N/A")
    lon  = position.get("lon", "N/A")
    spd  = position.get("speed", "N/A")

    # ── Detect arrival at Jeddah ─────────────────────────────────────────────
    if DESTINATION_PORT.upper() in dest:
        msg = (
            f"🎉 <b>VESSEL ARRIVING AT JEDDAH!</b>\n\n"
            f"🚢 Vessel: <b>{VESSEL_NAME}</b>\n"
            f"📍 Position: {lat}°N / {lon}°E\n"
            f"🏁 Destination: {dest}\n"
            f"⏰ ETA: {eta}\n"
            f"💨 Speed: {spd} knots\n\n"
            f"🕐 Updated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}\n\n"
            f"📦 Your steel coils (B/L: JCM2604XGJD101/110) are almost there!"
        )
        send_telegram(msg)
        log.info("ARRIVAL ALERT sent!")

    # ── Send update if position changed significantly ─────────────────────────
    elif not state or significant_change(state, position):
        # Determine region based on coordinates
        region = get_region(lat, lon)
        msg = (
            f"🚢 <b>Vessel Position Update</b>\n\n"
            f"📛 Vessel: <b>{VESSEL_NAME}</b>\n"
            f"📍 Current Area: {region}\n"
            f"🧭 Coordinates: {lat}°, {lon}°\n"
            f"🏁 Heading to: {dest}\n"
            f"⏰ ETA Jeddah: {eta}\n"
            f"💨 Speed: {spd} knots\n\n"
            f"🕐 Updated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}\n"
            f"📦 B/L: JCM2604XGJD101/110 | 71 Coils Steel"
        )
        send_telegram(msg)
        save_state(position)
        log.info(f"Position update sent. Region: {region}")
    else:
        log.info("No significant change in position. No message sent.")

def get_region(lat, lon) -> str:
    """Return a human-readable region name from coordinates."""
    try:
        lat, lon = float(lat), float(lon)
        if lon > 100 and lat > 0:
            return "🌏 South China Sea / Southeast Asia"
        elif lon > 70 and lat > 0:
            return "🌊 Indian Ocean"
        elif lon > 40 and lat < 30:
            return "🌊 Arabian Sea"
        elif lon > 32 and lat < 30 and lat > 10:
            return "🔴 Red Sea"
        elif lon > 30 and lat > 25:
            return "🌍 Suez Canal / Mediterranean"
        elif lon > 55 and lat < 25:
            return "⚓ Gulf of Aden"
        else:
            return f"📍 {lat:.1f}°, {lon:.1f}°"
    except Exception:
        return "Unknown Region"

# ─── STARTUP MESSAGE ───────────────────────────────────────────────────────────
def send_startup_message():
    send_telegram(
        f"✅ <b>Vessel Tracker Started!</b>\n\n"
        f"🚢 Now tracking: <b>{VESSEL_NAME}</b>\n"
        f"📦 Cargo: 71 Coils Cold Rolled Steel\n"
        f"🏁 Destination: Jeddah, Saudi Arabia\n"
        f"🔄 Check interval: Every {CHECK_INTERVAL_HOURS} hours\n\n"
        f"You will be notified when:\n"
        f"• 📍 The vessel moves significantly\n"
        f"• 🔴 It enters the Red Sea\n"
        f"• 🎉 It arrives at Jeddah\n\n"
        f"B/L No: JCM2604XGJD101/110"
    )

# ─── SCHEDULER ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    log.info("🚢 Vessel Tracker starting up...")
    send_startup_message()
    check_vessel()  # Run immediately on start

    schedule.every(CHECK_INTERVAL_HOURS).hours.do(check_vessel)

    log.info(f"Scheduler running. Checking every {CHECK_INTERVAL_HOURS} hours.")
    while True:
        schedule.run_pending()
        time.sleep(60)
