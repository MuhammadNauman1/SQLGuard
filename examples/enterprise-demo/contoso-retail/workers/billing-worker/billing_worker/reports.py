"""Exports for finance: outstanding invoices and the accounting export."""
import csv
import sys

from sqlalchemy import text

from .db import connect, engine


def outstanding(min_days: int = 30):
    with connect() as conn:
        cur = conn.cursor()
        cur.execute("EXEC billing.usp_GetOutstandingInvoices @MinDaysOverdue = ?", min_days)
        return cur.fetchall()


def accounting_export(out=sys.stdout) -> None:
    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT InvoiceNumber, OrderNumber, CustomerName, IssuedAt, Amount, TaxAmount FROM billing.vw_InvoiceExport"))
        writer = csv.writer(out)
        writer.writerow(["invoice", "order", "customer", "issued", "amount", "tax"])
        writer.writerows(rows)


def legacy_reconciliation():
    with engine.connect() as conn:
        return conn.execute(text("SELECT OrderNumber, LegacyRef FROM sales.Orders WHERE LegacyRef IS NOT NULL")).fetchall()
