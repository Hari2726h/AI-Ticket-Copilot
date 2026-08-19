import os
import sqlite3
from datetime import datetime
from pathlib import Path

import requests

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "orders.db"

# (order_id, order_date, delivery_status, refund_count, amount_inr, region, carrier)
ORDER_FIXTURES = [
    ("O-500", "2026-08-15", "in_transit", 0, 1200, "Mumbai", "BlueDart"),
    ("O-501", "2026-07-20", "delivered", 1, 2400, "Delhi", "Ekart"),
    ("O-502", "2026-07-29", "in_transit", 0, 899, "Chennai", "DTDC"),
    ("O-503", "2026-08-13", "delivered", 0, 650, "Pune", "XpressBees"),
    ("O-504", "2026-08-16", "delivered", 0, 1800, "Hyderabad", "BlueDart"),
    ("O-505", "2026-08-02", "processing", 0, 3200, "Delhi", "Delhivery"),
    ("O-506", "2026-08-11", "delivered", 0, 1499, "Chennai", "Ekart"),
    ("O-507", "2026-08-12", "in_transit", 0, 999, "Mumbai", "DTDC"),
    ("O-508", "2026-08-16", "in_transit", 0, 500, "Pune", "BlueDart"),
    ("O-509", "2026-08-14", "delivered", 0, 18500, "Hyderabad", "Delhivery"),
    ("O-510", "2026-08-15", "delivered", 0, 12000, "Delhi", "XpressBees"),
    # Incident Swarm cluster: 8 orders sharing region+carrier, all stuck in transit -
    # a real logistics disruption for app/incidents.py to detect.
    ("O-511", "2026-08-10", "in_transit", 0, 1500, "Bangalore", "Delhivery"),
    ("O-512", "2026-08-11", "in_transit", 0, 2200, "Bangalore", "Delhivery"),
    ("O-513", "2026-08-09", "in_transit", 0, 1800, "Bangalore", "Delhivery"),
    ("O-514", "2026-08-12", "in_transit", 0, 999, "Bangalore", "Delhivery"),
    ("O-515", "2026-08-10", "in_transit", 0, 2500, "Bangalore", "Delhivery"),
    ("O-516", "2026-08-11", "in_transit", 0, 1300, "Bangalore", "Delhivery"),
    ("O-517", "2026-08-09", "in_transit", 0, 1700, "Bangalore", "Delhivery"),
    ("O-518", "2026-08-12", "in_transit", 0, 2100, "Bangalore", "Delhivery"),
    ("O-523", "2026-08-13", "delivered", 0, 1900, "Bangalore", "Delhivery"),
    # Noise orders - similar-looking delivery complaints, but region/carrier don't match the
    # cluster above, to prove the clustering discriminates rather than grouping everything.
    ("O-519", "2026-08-11", "in_transit", 0, 1600, "Mumbai", "BlueDart"),
    ("O-520", "2026-08-10", "in_transit", 0, 1400, "Chennai", "Ekart"),
    ("O-521", "2026-08-12", "in_transit", 0, 1250, "Pune", "XpressBees"),
    ("O-522", "2026-08-11", "in_transit", 0, 1550, "Delhi", "Delhivery"),
]

# Set both of these to point get_order_status() at a real order API instead of the mock DB.
# Left unset, the mock DB is used directly - this is the safe default for a demo.
ORDER_API_URL = os.environ.get("ORDER_API_URL")
ORDER_API_KEY = os.environ.get("ORDER_API_KEY")


def setup_mock_db():
    conn = sqlite3.connect(DB_PATH)
    # DROP + recreate rather than CREATE IF NOT EXISTS - this is a static mock fixture table,
    # not user data, so a schema change (e.g. adding `amount`) shouldn't require a migration.
    conn.execute("DROP TABLE IF EXISTS orders")
    conn.execute("""
        CREATE TABLE orders (
            order_id TEXT PRIMARY KEY,
            order_date TEXT,
            delivery_status TEXT,
            refund_count INTEGER,
            amount INTEGER,
            region TEXT,
            carrier TEXT
        )
    """)
    conn.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?, ?)", ORDER_FIXTURES)
    conn.commit()
    conn.close()


def _get_order_status_mock(order_id):
    setup_mock_db()
    conn = sqlite3.connect(DB_PATH)
    row = conn.execute(
        "SELECT order_date, delivery_status, refund_count, amount, region, carrier FROM orders WHERE order_id = ?",
        (order_id,),
    ).fetchone()
    conn.close()

    if row is None:
        return None

    order_date, delivery_status, refund_count, amount, region, carrier = row
    days_since_order = (datetime.now() - datetime.strptime(order_date, "%Y-%m-%d")).days
    return {
        "order_id": order_id,
        "days_since_order": days_since_order,
        "delivery_status": delivery_status,
        "refund_count": refund_count,
        "amount": amount,
        "region": region,
        "carrier": carrier,
    }


def _get_order_status_live(order_id):
    """Calls a real order API. Raises on any failure - callers must catch and fall back.

    NOTE: the response field names below (order_date/delivery_status/refund_count/amount/region/
    carrier) are placeholders. Update this function to match your real order API's response
    shape once you have API docs/credentials to test against - nothing else in the app needs to
    change, since this always returns the same dict shape as _get_order_status_mock().
    """
    resp = requests.get(
        f"{ORDER_API_URL.rstrip('/')}/orders/{order_id}",
        headers={"Authorization": f"Bearer {ORDER_API_KEY}"},
        timeout=3,
    )
    resp.raise_for_status()
    data = resp.json()

    order_date = data["order_date"]
    days_since_order = (datetime.now() - datetime.strptime(order_date, "%Y-%m-%d")).days
    return {
        "order_id": order_id,
        "days_since_order": days_since_order,
        "delivery_status": data["delivery_status"],
        "refund_count": data["refund_count"],
        "amount": data["amount"],
        "region": data.get("region"),
        "carrier": data.get("carrier"),
    }


def get_order_status(order_id):
    if order_id is None:
        return None

    if ORDER_API_URL and ORDER_API_KEY:
        try:
            return _get_order_status_live(order_id)
        except Exception as e:
            print(f"[db] live order lookup failed for {order_id} ({e}) - falling back to mock DB")

    return _get_order_status_mock(order_id)
