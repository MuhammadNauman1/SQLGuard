"""Nightly invoicing: invoice delivered orders and reserve replacement stock for back-orders."""
from .db import connect


def invoice_order(order_id: int, due_days: int = 30, notes: str | None = None) -> None:
    with connect() as conn:
        cur = conn.cursor()
        cur.execute("EXEC billing.usp_CreateInvoice @OrderId = ?, @DueDays = ?, @Notes = ?, @InvoiceId = NULL",
                    order_id, due_days, notes)
        conn.commit()


def reserve_back_order(order_id: int, sku: str, quantity: int) -> None:
    with connect() as conn:
        cur = conn.cursor()
        cur.execute("{CALL inventory.usp_ReserveStock (?, ?, ?, ?)}", order_id, sku, quantity, 0)
        conn.commit()


def record_payment(invoice_id: int, amount, method: str, reference: str | None) -> None:
    with connect() as conn:
        cur = conn.cursor()
        cur.callproc("billing.usp_PostPayment", [invoice_id, amount, method, reference])
        conn.commit()
