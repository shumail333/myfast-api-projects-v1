import os
import sqlite3
from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel

app = FastAPI(title="Smart Shopkeeper Udhaar Ledger")
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path("/tmp/ledger.db") if os.environ.get("VERCEL") else BASE_DIR / "ledger.db"



def get_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("""
        CREATE TABLE IF NOT EXISTS entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            item TEXT NOT NULL,
            qty INTEGER DEFAULT 1,
            unit_price REAL NOT NULL,
            amount REAL NOT NULL,
            paid_amount REAL DEFAULT 0,
            paid INTEGER DEFAULT 0
        )
    """)
    return conn


def normalize_pk_phone(raw: str) -> str:
    digits = "".join(ch for ch in raw if ch.isdigit())
    if digits.startswith("03") and len(digits) == 11:
        return "92" + digits[1:]
    return digits


class EntryCreate(BaseModel):
    customer_name: str
    phone: str
    item: str
    qty: int = 1
    unit_price: float


class PartialPay(BaseModel):
    pay_amount: float


@app.get("/")
def home():
    return FileResponse(BASE_DIR / "index.html")


@app.get("/api/entries")
def list_entries():
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM entries ORDER BY paid ASC, id DESC").fetchall()
        return [dict(r) for r in rows]


@app.post("/api/entries")
def add_entry(entry: EntryCreate):
    clean_phone = normalize_pk_phone(entry.phone)
    clean_name = entry.customer_name.strip()
    clean_item = entry.item.strip()
    added_total = entry.qty * entry.unit_price

    with get_db() as conn:
        existing = conn.execute(
            """SELECT * FROM entries
               WHERE paid = 0 AND phone = ? AND LOWER(item) = LOWER(?)""",
            (clean_phone, clean_item),
        ).fetchone()

        if existing:
            conn.execute(
                "UPDATE entries SET qty = qty + ?, amount = amount + ?, unit_price = ? WHERE id = ?",
                (entry.qty, added_total, entry.unit_price, existing["id"]),
            )
        else:
            conn.execute(
                """INSERT INTO entries (customer_name, phone, item, qty, unit_price, amount, paid_amount)
                   VALUES (?, ?, ?, ?, ?, ?, 0)""",
                (clean_name, clean_phone, clean_item, entry.qty, entry.unit_price, added_total),
            )
        conn.commit()
    return {"ok": True}


@app.patch("/api/entries/{entry_id}/repeat")
def repeat_item(entry_id: int):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM entries WHERE id = ? AND paid = 0", (entry_id,)).fetchone()
        if row:
            conn.execute(
                "UPDATE entries SET qty = qty + 1, amount = amount + unit_price WHERE id = ?",
                (entry_id,),
            )
            conn.commit()
    return {"ok": True}


@app.patch("/api/entries/{entry_id}/partial")
def partial_pay(entry_id: int, data: PartialPay):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM entries WHERE id = ? AND paid = 0", (entry_id,)).fetchone()
        if row and data.pay_amount > 0:
            new_paid = min(row["amount"], row["paid_amount"] + data.pay_amount)
            is_fully_paid = 1 if new_paid >= row["amount"] else 0
            conn.execute(
                "UPDATE entries SET paid_amount = ?, paid = ? WHERE id = ?",
                (new_paid, is_fully_paid, entry_id),
            )
            conn.commit()
    return {"ok": True}


@app.patch("/api/entries/{entry_id}/pay")
def mark_paid(entry_id: int):
    with get_db() as conn:
        conn.execute("UPDATE entries SET paid_amount = amount, paid = 1 WHERE id = ?", (entry_id,))
        conn.commit()
    return {"ok": True}
