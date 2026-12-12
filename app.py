import sqlite3
from pathlib import Path

from flask import Flask, jsonify, request, render_template, Response

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "expenses.db"
app = Flask(__name__)

DEFAULT_CATEGORIES = ["Food", "Rent", "Transport", "Books", "Entertainment"]

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL CHECK(kind IN ('income', 'expense')),
                category TEXT NOT NULL,
                amount_paise INTEGER NOT NULL CHECK(amount_paise > 0),
                description TEXT DEFAULT '',
                transaction_date TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS budgets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL UNIQUE,
                limit_paise INTEGER NOT NULL CHECK(limit_paise >= 0),
                alert_percent INTEGER NOT NULL DEFAULT 80
                    CHECK(alert_percent BETWEEN 1 AND 100)
            )
        """)
        for category in DEFAULT_CATEGORIES:
            conn.execute(
                "INSERT OR IGNORE INTO budgets(category, limit_paise, alert_percent) VALUES (?, 0, 80)",
                (category,)
            )

def to_paise(value):
    """Convert a user-entered decimal amount to integer paise (2 decimal places)."""
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError):
        raise ValueError("Enter a valid amount.")
    if not amount.is_finite() or amount <= 0:
        raise ValueError("Amount must be greater than zero.")
    return int(amount * 100)

def valid_month(month):
    try:
        date.fromisoformat(month + "-01")
        return month
    except (ValueError, TypeError):
        raise ValueError("Month must be in YYYY-MM format.")

def row_dict(row):
    item = dict(row)
    item["amount"] = f'{item.pop("amount_paise") / 100:.2f}' if "amount_paise" in item else None
    return item

@app.get("/")
def home():
    return render_template("index.html")

@app.get("/api/transactions")
def list_transactions():
    month = request.args.get("month")
    sql = "SELECT * FROM transactions"
    params = []
    if month:
        try:
            valid_month(month)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        sql += " WHERE substr(transaction_date, 1, 7) = ?"
        params.append(month)
    sql += " ORDER BY transaction_date DESC, id DESC"
    with db() as conn:
        rows = conn.execute(sql, params).fetchall()
    return jsonify([row_dict(r) for r in rows])

@app.post("/api/transactions")
def create_transaction():
    data = request.get_json(silent=True) or {}
    try:
        kind = data.get("kind")
        category = str(data.get("category", "")).strip()
        description = str(data.get("description", "")).strip()
        txn_date = str(data.get("transaction_date", ""))
        amount_paise = to_paise(data.get("amount"))
        date.fromisoformat(txn_date)
        if kind not in ("income", "expense"):
            raise ValueError("Choose income or expense.")
        if not category:
            raise ValueError("Category is required.")
        with db() as conn:
            cur = conn.execute(
                """INSERT INTO transactions(kind, category, amount_paise, description, transaction_date)
                   VALUES (?, ?, ?, ?, ?)""",
                (kind, category, amount_paise, description, txn_date)
            )
            new_id = cur.lastrowid
            row = conn.execute("SELECT * FROM transactions WHERE id=?", (new_id,)).fetchone()
        return jsonify(row_dict(row)), 201
    except (ValueError, TypeError) as exc:
        return jsonify(error=str(exc) or "Check the submitted details."), 400

@app.put("/api/transactions/<int:txn_id>")
def update_transaction(txn_id):
    data = request.get_json(silent=True) or {}
    try:
        kind = data.get("kind")
        category = str(data.get("category", "")).strip()
        description = str(data.get("description", "")).strip()
        txn_date = str(data.get("transaction_date", ""))
        amount_paise = to_paise(data.get("amount"))
        date.fromisoformat(txn_date)
        if kind not in ("income", "expense") or not category:
            raise ValueError("Choose a valid type and category.")
        with db() as conn:
            cur = conn.execute(
                """UPDATE transactions SET kind=?, category=?, amount_paise=?, description=?, transaction_date=?
                   WHERE id=?""",
                (kind, category, amount_paise, description, txn_date, txn_id)
            )
            if cur.rowcount == 0:
                return jsonify(error="Transaction not found."), 404
            row = conn.execute("SELECT * FROM transactions WHERE id=?", (txn_id,)).fetchone()
        return jsonify(row_dict(row))
    except (ValueError, TypeError) as exc:
        return jsonify(error=str(exc) or "Check the submitted details."), 400

@app.delete("/api/transactions/<int:txn_id>")
def delete_transaction(txn_id):
    with db() as conn:
        cur = conn.execute("DELETE FROM transactions WHERE id=?", (txn_id,))
    if cur.rowcount == 0:
        return jsonify(error="Transaction not found."), 404
    return jsonify(message="Transaction deleted.")

@app.get("/api/budgets")
def list_budgets():
    with db() as conn:
        rows = conn.execute("SELECT * FROM budgets ORDER BY category").fetchall()
    return jsonify([dict(r, limit=f'{r["limit_paise"] / 100:.2f}') for r in rows])

@app.put("/api/budgets/<int:budget_id>")
def update_budget(budget_id):
    data = request.get_json(silent=True) or {}
    try:
        limit = Decimal(str(data.get("limit"))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        alert = int(data.get("alert_percent", 80))
        if not limit.is_finite() or limit < 0:
            raise ValueError("Budget cannot be negative.")
        if not 1 <= alert <= 100:
            raise ValueError("Alert threshold must be between 1 and 100.")
        with db() as conn:
            cur = conn.execute(
                "UPDATE budgets SET limit_paise=?, alert_percent=? WHERE id=?",
                (int(limit * 100), alert, budget_id)
            )
        if cur.rowcount == 0:
            return jsonify(error="Budget not found."), 404
        return jsonify(message="Budget saved.")
    except (ValueError, TypeError, InvalidOperation) as exc:
        return jsonify(error=str(exc) or "Enter valid budget details."), 400

@app.get("/api/summary")
def monthly_summary():
    month = request.args.get("month", date.today().strftime("%Y-%m"))
    try:
        valid_month(month)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400

    # Aggregate in SQL; all sums stay as integer paise to avoid float rounding errors.
    with db() as conn:
        totals = conn.execute("""
            SELECT kind, COALESCE(SUM(amount_paise), 0) AS total_paise
            FROM transactions
            WHERE substr(transaction_date, 1, 7) = ?
            GROUP BY kind
        """, (month,)).fetchall()
        category_rows = conn.execute("""
            SELECT category, SUM(amount_paise) AS spent_paise
            FROM transactions
            WHERE kind='expense' AND substr(transaction_date, 1, 7)=?
            GROUP BY category
        """, (month,)).fetchall()
        budget_rows = conn.execute("SELECT * FROM budgets ORDER BY category").fetchall()

    totals_map = {r["kind"]: r["total_paise"] for r in totals}
    spent_map = {r["category"]: r["spent_paise"] for r in category_rows}
    categories = []
    for b in budget_rows:
        spent = spent_map.get(b["category"], 0)
        limit = b["limit_paise"]
        percent = (spent / limit * 100) if limit else 0
        categories.append({
            "category": b["category"],
            "spent": f"{spent / 100:.2f}",
            "limit": f"{limit / 100:.2f}",
            "percent": round(percent, 1),
            "alert_percent": b["alert_percent"],
            "status": "over" if limit and spent > limit else (
                "alert" if limit and percent >= b["alert_percent"] else "ok"
            )
        })
    income = totals_map.get("income", 0)
    expenses = totals_map.get("expense", 0)
    return jsonify({
        "month": month,
        "income": f"{income / 100:.2f}",
        "expenses": f"{expenses / 100:.2f}",
        "balance": f"{(income - expenses) / 100:.2f}",
        "categories": categories
    })

@app.get("/api/export.csv")
def export_csv():
    month = request.args.get("month", date.today().strftime("%Y-%m"))
    try:
        valid_month(month)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    with db() as conn:
        rows = conn.execute("""
            SELECT transaction_date, kind, category, description, amount_paise
            FROM transactions
            WHERE substr(transaction_date, 1, 7)=?
            ORDER BY transaction_date, id
        """, (month,)).fetchall()
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["Date", "Type", "Category", "Description", "Amount (INR)"])
    for r in rows:
        writer.writerow([r["transaction_date"], r["kind"], r["category"], r["description"],
                         f'{r["amount_paise"] / 100:.2f}'])
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="expenses-{month}.csv"'}
    )

init_db()

if __name__ == "__main__":
    app.run(debug=True)