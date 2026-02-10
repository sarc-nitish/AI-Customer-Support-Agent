import sqlite3
from pathlib import Path
from typing import Optional, Dict, Any, List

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
                "can_cancel, can_refund, expected_delivery, ordered_at, "
                "product_name, refund_initiated_at "
                "FROM orders WHERE order_id = ?"
            ),
            (order_id,),
        ).fetchone()
    return dict(row) if row else None


def get_recent_orders_for_user(user_name: str, limit: int = 3) -> List[Dict[str, Any]]:
    with _get_connection() as conn:
        rows = conn.execute(
            """
            SELECT order_id, user_name, product_name, status, payment_status, ordered_at
            FROM orders
            WHERE lower(user_name) = lower(?)
            ORDER BY datetime(ordered_at) DESC, CAST(order_id AS INTEGER) DESC
            LIMIT ?
            """,
            (user_name, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def get_recent_orders(limit: int = 3) -> List[Dict[str, Any]]:
    with _get_connection() as conn:
        rows = conn.execute(
            """
            SELECT order_id, user_name, product_name, status, payment_status, ordered_at
            FROM orders
            ORDER BY datetime(ordered_at) DESC, CAST(order_id AS INTEGER) DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_orders_for_name_lookup(name_query: str, limit: int = 12) -> List[Dict[str, Any]]:
    search = f"%{(name_query or '').strip()}%"
    if search == "%%":
        return []
    with _get_connection() as conn:
        rows = conn.execute(
            """
            SELECT order_id, user_name, product_name, status, payment_status,
                   can_cancel, can_refund, ordered_at, expected_delivery
            FROM orders
            WHERE lower(user_name) LIKE lower(?)
            ORDER BY datetime(ordered_at) DESC, CAST(order_id AS INTEGER) DESC
            LIMIT ?
            """,
            (search, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def get_refund_policy() -> Optional[str]:
    with _get_connection() as conn:
        row = conn.execute(
            "SELECT policy_text FROM refund_policy ORDER BY id DESC LIMIT 1"
        ).fetchone()
    return row["policy_text"] if row else None


def get_recent_chat_logs(limit: int = 10) -> List[Dict[str, Any]]:
    with _get_connection() as conn:
        rows = conn.execute(
            """
            SELECT log_id, user_message, agent_response, intent, order_id, language, created_at
            FROM chat_logs
            ORDER BY log_id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def _insert_ticket(
    conn: sqlite3.Connection,
    order_id: Optional[str],
    issue: str,
    contact_number: Optional[str],
    priority: str,
    escalation_reason: Optional[str],
) -> int:
    cursor = conn.execute(
        (
            "INSERT INTO tickets (order_id, issue, status, contact_number, priority, escalation_reason, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)"
        ),
        (order_id, issue, "open", contact_number, priority, escalation_reason),
    )
    return int(cursor.lastrowid)


def create_ticket(
    order_id: Optional[str],
    issue: str,
    contact_number: Optional[str] = None,
    priority: str = "normal",
    escalation_reason: Optional[str] = None,
) -> int:
    with _get_connection() as conn:
        ticket_id = _insert_ticket(
            conn,
            order_id,
            issue,
            contact_number,
            priority,
            escalation_reason,
        )
        conn.commit()
        return ticket_id


def update_ticket_contact(ticket_id: int, contact_number: str) -> bool:
    with _get_connection() as conn:
        cursor = conn.execute(
            """
            UPDATE tickets
            SET contact_number = ?
            WHERE ticket_id = ?
            """,
            (contact_number, ticket_id),
        )
        conn.commit()
        return cursor.rowcount > 0


def get_latest_open_ticket_without_contact(order_id: Optional[str]) -> Optional[Dict[str, Any]]:
    with _get_connection() as conn:
        if order_id:
            row = conn.execute(
                """
                SELECT ticket_id, order_id, issue, status, contact_number, priority, escalation_reason, created_at
                FROM tickets
                WHERE status = 'open' AND contact_number IS NULL AND order_id = ?
                ORDER BY ticket_id DESC
                LIMIT 1
                """,
                (order_id,),
            ).fetchone()
        else:
            row = conn.execute(
                """
                SELECT ticket_id, order_id, issue, status, contact_number, priority, escalation_reason, created_at
                FROM tickets
                WHERE status = 'open' AND contact_number IS NULL
                ORDER BY ticket_id DESC
                LIMIT 1
                """
            ).fetchone()
    return dict(row) if row else None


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


def cancel_order(order_id: str, reason: str) -> Dict[str, Any]:
    with _get_connection() as conn:
        order = conn.execute(
            (
                "SELECT status, payment_status, can_cancel, can_refund "
                "FROM orders WHERE order_id = ?"
            ),
            (order_id,),
        ).fetchone()
        if order is None:
            return {"success": False, "error": "not_found"}

        status = (order["status"] or "").lower()
        can_cancel = (order["can_cancel"] or "").lower()
        if can_cancel != "yes" or status in {"delivered", "cancelled", "returned", "return_requested"}:
            return {"success": False, "error": "not_eligible", "status": status}

        current_payment = (order["payment_status"] or "").lower()
        can_refund = (order["can_refund"] or "").lower()
        updated_payment = order["payment_status"]
        refund_initiated = False
        refund_initiated_at = None
        if current_payment in {"paid", "cod_paid"} and can_refund == "yes":
            updated_payment = "refund_initiated"
            refund_initiated = True
            refund_initiated_at = conn.execute(
                "SELECT date('now') AS today"
            ).fetchone()["today"]

        if refund_initiated:
            conn.execute(
                (
                    "UPDATE orders "
                    "SET status = ?, can_cancel = ?, can_refund = ?, payment_status = ?, expected_delivery = ?, refund_initiated_at = date('now') "
                    "WHERE order_id = ?"
                ),
                ("cancelled", "no", "no", updated_payment, None, order_id),
            )
        else:
            conn.execute(
                (
                    "UPDATE orders "
                    "SET status = ?, can_cancel = ?, can_refund = ?, payment_status = ?, expected_delivery = ? "
                    "WHERE order_id = ?"
                ),
                ("cancelled", "no", "no", updated_payment, None, order_id),
            )
        ticket_id = _insert_ticket(
            conn,
            order_id,
            f"Cancellation request approved. Reason: {reason}",
            None,
            "normal",
            None,
        )
        conn.commit()
        return {
            "success": True,
            "status": "cancelled",
            "ticket_id": ticket_id,
            "refund_initiated": refund_initiated,
            "refund_initiated_at": refund_initiated_at,
        }


def create_return_or_refund_request(
    order_id: str,
    reason: str,
    request_type: str = "return/refund",
) -> Dict[str, Any]:
    with _get_connection() as conn:
        order = conn.execute(
            (
                "SELECT status, payment_status, can_refund "
                "FROM orders WHERE order_id = ?"
            ),
            (order_id,),
        ).fetchone()
        if order is None:
            return {"success": False, "error": "not_found"}

        status = (order["status"] or "").lower()
        can_refund = (order["can_refund"] or "").lower()

        if status != "delivered":
            return {"success": False, "error": "not_eligible", "status": status}
        if can_refund != "yes":
            return {"success": False, "error": "not_eligible", "status": status}

        current_payment = (order["payment_status"] or "").lower()
        updated_payment = order["payment_status"]
        refund_initiated = False
        refund_initiated_at = None
        if current_payment in {"paid", "cod_paid"}:
            updated_payment = "refund_initiated"
            refund_initiated = True
            refund_initiated_at = conn.execute(
                "SELECT date('now') AS today"
            ).fetchone()["today"]

        if refund_initiated:
            conn.execute(
                (
                    "UPDATE orders "
                    "SET status = ?, can_cancel = ?, can_refund = ?, payment_status = ?, expected_delivery = ?, refund_initiated_at = date('now') "
                    "WHERE order_id = ?"
                ),
                ("return_requested", "no", "no", updated_payment, None, order_id),
            )
        else:
            conn.execute(
                (
                    "UPDATE orders "
                    "SET status = ?, can_cancel = ?, can_refund = ?, payment_status = ?, expected_delivery = ? "
                    "WHERE order_id = ?"
                ),
                ("return_requested", "no", "no", updated_payment, None, order_id),
            )
        ticket_id = _insert_ticket(
            conn,
            order_id,
            f"{request_type.title()} request created. Reason: {reason}",
            None,
            "normal",
            None,
        )
        conn.commit()
        return {
            "success": True,
            "status": "return_requested",
            "ticket_id": ticket_id,
            "refund_initiated": refund_initiated,
            "refund_initiated_at": refund_initiated_at,
        }
