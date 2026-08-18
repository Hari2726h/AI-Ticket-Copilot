import os
import sqlite3
from datetime import datetime
from pathlib import Path

import requests

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "orders.db"

# (order_id, order_date, delivery_status, refund_count, amount_inr)
ORDER_FIXTURES = [
    ("O-500", "2026-08-15", "in_transit", 0, 1200),
    ("O-501", "2026-07-20", "delivered", 1, 2400),
    ("O-502", "2026-07-29", "in_transit", 0, 899),
    ("O-503", "2026-08-13", "delivered", 0, 650),
    ("O-504", "2026-08-16", "delivered", 0, 1800),
    ("O-505", "2026-08-02", "processing", 0, 3200),
    ("O-506", "2026-08-11", "delivered", 0, 1499),
    ("O-507", "2026-08-12", "in_transit", 0, 999),
    ("O-508", "2026-08-16", "in_transit", 0, 500),
    ("O-509", "2026-08-14", "delivered", 0, 18500),
    ("O-510", "2026-08-15", "delivered", 0, 12000),
]

# Set both of these to point get_order_status() at a real order API instead of the mock DB.
# Left unset, the mock DB is used directly - this is the safe default for a demo.
KAPTURE_API_URL = os.environ.get("KAPTURE_API_URL")
KAPTURE_API_KEY = os.environ.get("KAPTURE_API_KEY")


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
            amount INTEGER
        )
    """)
    conn.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?)", ORDER_FIXTURES)
    conn.commit()
    conn.close()


def _get_order_status_mock(order_id):
    setup_mock_db()
    conn = sqlite3.connect(DB_PATH)
    row = conn.execute(
        "SELECT order_date, delivery_status, refund_count, amount FROM orders WHERE order_id = ?",
        (order_id,),
    ).fetchone()
    conn.close()

    if row is None:
        return None

    order_date, delivery_status, refund_count, amount = row
    days_since_order = (datetime.now() - datetime.strptime(order_date, "%Y-%m-%d")).days
    return {
        "order_id": order_id,
        "days_since_order": days_since_order,
        "delivery_status": delivery_status,
        "refund_count": refund_count,
        "amount": amount,
    }


def _get_order_status_live(order_id):
    """Calls a real order API. Raises on any failure - callers must catch and fall back.

    NOTE: the response field names below (order_date/delivery_status/refund_count/amount) are
    placeholders. Update this function to match Kapture's actual order API response shape
    once you have API docs/credentials to test against - nothing else in the app needs to
    change, since this always returns the same dict shape as _get_order_status_mock().
    """
    resp = requests.get(
        f"{KAPTURE_API_URL.rstrip('/')}/orders/{order_id}",
        headers={"Authorization": f"Bearer {KAPTURE_API_KEY}"},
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
    }


def get_order_status(order_id):
    if order_id is None:
        return None

    if KAPTURE_API_URL and KAPTURE_API_KEY:
        try:
            return _get_order_status_live(order_id)
        except Exception as e:
            print(f"[db] live order lookup failed for {order_id} ({e}) - falling back to mock DB")

    return _get_order_status_mock(order_id)
