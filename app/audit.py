import json
import sqlite3
from datetime import datetime
from pathlib import Path

AUDIT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "audit_log.db"


def _setup_audit_db():
    conn = sqlite3.connect(AUDIT_DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_id TEXT,
            timestamp TEXT,
            model TEXT,
            requested_action TEXT,
            confidence REAL,
            evidence TEXT,
            firewall_passed INTEGER,
            risk TEXT,
            decision_action TEXT,
            decision_reason TEXT,
            reply_validated INTEGER,
            reply_violations TEXT,
            reply_retries INTEGER,
            execution_result TEXT,
            duration_seconds REAL
        )
    """)
    conn.commit()
    conn.close()


def log_decision(entry):
    _setup_audit_db()
    conn = sqlite3.connect(AUDIT_DB_PATH)
    conn.execute(
        """
        INSERT INTO audit_log (
            ticket_id, timestamp, model, requested_action, confidence, evidence,
            firewall_passed, risk, decision_action, decision_reason,
            reply_validated, reply_violations, reply_retries, execution_result, duration_seconds
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            entry["ticket_id"],
            entry["timestamp"],
            entry["model"],
            entry["requested_action"],
            entry["confidence"],
            json.dumps(entry["evidence"]),
            int(entry["firewall_passed"]),
            entry["risk"],
            entry["decision_action"],
            entry["decision_reason"],
            int(entry["reply_validated"]),
            json.dumps(entry["reply_violations"]),
            entry["reply_retries"],
            json.dumps(entry["execution_result"]) if entry["execution_result"] else None,
            entry.get("duration_seconds"),
        ),
    )
    conn.commit()
    conn.close()


def log_approval_action(ticket_id, human_decision, execution_result=None):
    """Logs a human's decision on a pending high-risk ticket (approve/reject/take_over) as its
    own audit row - `model` is set to "human:<decision>" so it's clearly distinguishable from
    the AI-generated rows for the same ticket_id."""
    _setup_audit_db()
    conn = sqlite3.connect(AUDIT_DB_PATH)
    conn.execute(
        """
        INSERT INTO audit_log (
            ticket_id, timestamp, model, requested_action, confidence, evidence,
            firewall_passed, risk, decision_action, decision_reason,
            reply_validated, reply_violations, reply_retries, execution_result, duration_seconds
        ) VALUES (?, ?, ?, NULL, NULL, NULL, 1, NULL, ?, ?, 1, '[]', 0, ?, NULL)
        """,
        (
            ticket_id,
            new_timestamp(),
            f"human:{human_decision}",
            "auto_resolve" if human_decision == "approved" else "escalate",
            f"human agent {human_decision} the pending high-risk action",
            json.dumps(execution_result) if execution_result else None,
        ),
    )
    conn.commit()
    conn.close()


def get_audit_log(limit=200):
    _setup_audit_db()
    conn = sqlite3.connect(AUDIT_DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def new_timestamp():
    return datetime.now().isoformat(timespec="seconds")
