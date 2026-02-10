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
    if "ordered_at" not in columns:
        conn.execute("ALTER TABLE orders ADD COLUMN ordered_at TEXT")
    if "product_name" not in columns:
        conn.execute("ALTER TABLE orders ADD COLUMN product_name TEXT")
    if "refund_initiated_at" not in columns:
        conn.execute("ALTER TABLE orders ADD COLUMN refund_initiated_at TEXT")


def _ensure_tickets_columns(conn: sqlite3.Connection) -> None:
    columns = {
        row[1]
        for row in conn.execute("PRAGMA table_info(tickets)").fetchall()
    }
    if "contact_number" not in columns:
        conn.execute("ALTER TABLE tickets ADD COLUMN contact_number TEXT")
    if "priority" not in columns:
        conn.execute("ALTER TABLE tickets ADD COLUMN priority TEXT")
    if "escalation_reason" not in columns:
        conn.execute("ALTER TABLE tickets ADD COLUMN escalation_reason TEXT")
    if "created_at" not in columns:
        conn.execute("ALTER TABLE tickets ADD COLUMN created_at TEXT")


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
                expected_delivery TEXT,
                ordered_at TEXT,
                product_name TEXT,
                refund_initiated_at TEXT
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
                status TEXT,
                contact_number TEXT,
                priority TEXT DEFAULT 'normal',
                escalation_reason TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        _ensure_tickets_columns(conn)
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
            ("12345", "Nitish", "delivered", "paid", "no", "yes", "2026-02-01", "2026-01-25", "Wireless Earbuds", None),
            ("67890", "Rahul", "shipped", "paid", "yes", "no", "2026-02-12", "2026-02-08", "Running Shoes", None),
            ("11111", "Aman", "placed", "paid", "yes", "yes", "2026-02-14", "2026-02-09", "Gaming Mouse", None),
            ("22222", "Priya", "processing", "paid", "yes", "yes", "2026-02-16", "2026-02-09", "Bluetooth Speaker", None),
            ("33333", "Sneha", "shipped", "paid", "no", "no", "2026-02-11", "2026-02-07", "Skin Care Kit", None),
            ("44444", "Vikram", "out_for_delivery", "paid", "no", "no", "2026-02-10", "2026-02-08", "Smart Watch", None),
            ("55555", "Karan", "cancelled", "refund_initiated", "no", "yes", None, "2026-01-30", "Laptop Stand", "2026-02-01"),
            ("66666", "Aarti", "returned", "refunded", "no", "no", None, "2026-01-24", "Kitchen Mixer", None),
            ("77777", "Rohit", "placed", "pending", "yes", "no", "2026-02-18", "2026-02-10", "Graphic T-Shirt", None),
            ("88888", "Neha", "delivered", "cod_paid", "no", "no", "2026-02-03", "2026-01-29", "Phone Case", None),
            ("99901", "Nitish", "processing", "paid", "yes", "yes", "2026-02-15", "2026-02-09", "Travel Backpack", None),
            ("99902", "Nitish", "shipped", "paid", "no", "no", "2026-02-12", "2026-02-08", "Sports Bottle", None),
            ("99903", "Nitish", "delivered", "paid", "no", "yes", "2026-02-04", "2026-01-28", "USB-C Charger", None),
        ]
        conn.executemany(
            """
            INSERT INTO orders
            (order_id, user_name, status, payment_status, can_cancel, can_refund, expected_delivery, ordered_at, product_name, refund_initiated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(order_id) DO NOTHING
            """,
            orders,
        )
        conn.executemany(
            """
            UPDATE orders
            SET product_name = ?
            WHERE order_id = ? AND (product_name IS NULL OR product_name = 'General Product')
            """,
            [(row[8], row[0]) for row in orders],
        )
        conn.executemany(
            """
            UPDATE orders
            SET refund_initiated_at = ?
            WHERE order_id = ? AND lower(payment_status) = 'refund_initiated'
                  AND (refund_initiated_at IS NULL OR refund_initiated_at = date('now'))
            """,
            [(row[9], row[0]) for row in orders if row[9]],
        )
        conn.execute(
            """
            UPDATE orders
            SET ordered_at = COALESCE(ordered_at, expected_delivery, date('now'))
            WHERE ordered_at IS NULL
            """
        )
        conn.execute(
            """
            UPDATE orders
            SET product_name = COALESCE(product_name, 'General Product')
            WHERE product_name IS NULL
            """
        )
        conn.execute(
            """
            UPDATE orders
            SET refund_initiated_at = CASE
                WHEN lower(payment_status) = 'refund_initiated' THEN COALESCE(refund_initiated_at, date(ordered_at, '+2 day'), date('now'))
                ELSE NULL
            END
            """
        )
        conn.execute(
            """
            UPDATE tickets
            SET priority = COALESCE(priority, 'normal'),
                created_at = COALESCE(created_at, datetime('now'))
            """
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
