import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
DB_PATH = BASE_DIR / "support.db"
REFUND_POLICY_PDF = BASE_DIR / "data" / "refund_policy.pdf"
DEFAULT_POLICY = (
    "Refunds are applicable within 7 days of delivery. "
    "Shipped orders are not eligible for refund. "
    "Cancelled orders are refunded within 3-5 business days."
)


def _load_policy_text_from_pdf() -> str:
    if not REFUND_POLICY_PDF.exists():
        return DEFAULT_POLICY
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(REFUND_POLICY_PDF))
        pages = [page.extract_text() or "" for page in reader.pages]
        text = "\n".join(pages).strip()
        return text or DEFAULT_POLICY
    except Exception:
        return DEFAULT_POLICY


def _ensure_orders_columns(conn: sqlite3.Connection) -> None:
    columns = {
        row[1]
        for row in conn.execute("PRAGMA table_info(orders)").fetchall()
    }
    if "expected_delivery" not in columns:
        conn.execute("ALTER TABLE orders ADD COLUMN expected_delivery TEXT")


def init_db() -> None:
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS orders (
                order_id TEXT PRIMARY KEY,
                user_name TEXT,
                status TEXT,
                payment_status TEXT,
                can_cancel TEXT,
                can_refund TEXT,
                expected_delivery TEXT
            )
            """
        )
        _ensure_orders_columns(conn)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS refund_policy (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                policy_text TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tickets (
                ticket_id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id TEXT,
                issue TEXT,
                status TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_logs (
                log_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_message TEXT NOT NULL,
                agent_response TEXT NOT NULL,
                intent TEXT NOT NULL,
                order_id TEXT,
                language TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        orders = [
            ("12345", "Nitish", "delivered", "paid", "no", "yes", "2026-02-01"),
            ("67890", "Rahul", "shipped", "paid", "yes", "no", "2026-02-12"),
            ("11111", "Aman", "placed", "paid", "yes", "yes", "2026-02-14"),
            ("22222", "Priya", "processing", "paid", "yes", "yes", "2026-02-16"),
            ("33333", "Sneha", "shipped", "paid", "no", "no", "2026-02-11"),
            ("44444", "Vikram", "out_for_delivery", "paid", "no", "no", "2026-02-10"),
            ("55555", "Karan", "cancelled", "refund_initiated", "no", "yes", None),
            ("66666", "Aarti", "returned", "refunded", "no", "no", None),
            ("77777", "Rohit", "placed", "pending", "yes", "no", "2026-02-18"),
            ("88888", "Neha", "delivered", "cod_paid", "no", "no", "2026-02-03"),
        ]
        conn.executemany(
            """
            INSERT INTO orders
            (order_id, user_name, status, payment_status, can_cancel, can_refund, expected_delivery)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(order_id) DO UPDATE SET
                user_name = excluded.user_name,
                status = excluded.status,
                payment_status = excluded.payment_status,
                can_cancel = excluded.can_cancel,
                can_refund = excluded.can_refund,
                expected_delivery = excluded.expected_delivery
            """,
            orders,
        )

        existing_policy = conn.execute(
            "SELECT id FROM refund_policy ORDER BY id DESC LIMIT 1"
        ).fetchone()
        policy_text = _load_policy_text_from_pdf()
        if existing_policy is None:
            conn.execute(
                "INSERT INTO refund_policy (policy_text) VALUES (?)",
                (policy_text,),
            )
        else:
            conn.execute(
                "UPDATE refund_policy SET policy_text = ? WHERE id = ?",
                (policy_text, existing_policy[0]),
            )

        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    init_db()
    print(f"Initialized database at {DB_PATH}")
