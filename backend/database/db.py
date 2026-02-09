import sqlite3
from pathlib import Path
from typing import Optional, Dict, Any

BASE_DIR = Path(__file__).resolve().parents[2]
DB_PATH = BASE_DIR / "support.db"


def _get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def get_order(order_id: str) -> Optional[Dict[str, Any]]:
    with _get_connection() as conn:
        row = conn.execute(
            (
                "SELECT order_id, user_name, status, payment_status, "
                "can_cancel, can_refund, expected_delivery "
                "FROM orders WHERE order_id = ?"
            ),
            (order_id,),
        ).fetchone()
    return dict(row) if row else None


def get_refund_policy() -> Optional[str]:
    with _get_connection() as conn:
        row = conn.execute(
            "SELECT policy_text FROM refund_policy ORDER BY id DESC LIMIT 1"
        ).fetchone()
    return row["policy_text"] if row else None


def create_ticket(order_id: Optional[str], issue: str) -> int:
    with _get_connection() as conn:
        cursor = conn.execute(
            "INSERT INTO tickets (order_id, issue, status) VALUES (?, ?, ?)",
            (order_id, issue, "open"),
        )
        conn.commit()
        return int(cursor.lastrowid)


def log_chat_interaction(
    user_message: str,
    agent_response: str,
    intent: str,
    order_id: Optional[str],
    language: str,
) -> int:
    with _get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO chat_logs (user_message, agent_response, intent, order_id, language)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_message, agent_response, intent, order_id, language),
        )
        conn.commit()
        return int(cursor.lastrowid)


def get_latest_chat_log() -> Optional[Dict[str, Any]]:
    with _get_connection() as conn:
        row = conn.execute(
            """
            SELECT log_id, user_message, agent_response, intent, order_id, language, created_at
            FROM chat_logs
            ORDER BY log_id DESC
            LIMIT 1
            """
        ).fetchone()
    return dict(row) if row else None


def cancel_order(order_id: str) -> bool:
    with _get_connection() as conn:
        order = conn.execute(
            "SELECT payment_status, can_refund FROM orders WHERE order_id = ?",
            (order_id,),
        ).fetchone()
        if order is None:
            return False

        current_payment = (order["payment_status"] or "").lower()
        can_refund = (order["can_refund"] or "").lower()
        updated_payment = order["payment_status"]
        if current_payment == "paid" and can_refund == "yes":
            updated_payment = "refund_initiated"

        cursor = conn.execute(
            (
                "UPDATE orders "
                "SET status = ?, can_cancel = ?, payment_status = ?, expected_delivery = ? "
                "WHERE order_id = ?"
            ),
            ("cancelled", "no", updated_payment, None, order_id),
        )
        conn.commit()
        return cursor.rowcount > 0
