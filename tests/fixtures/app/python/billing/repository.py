import pyodbc
from sqlalchemy import Column, Integer, String
from sqlalchemy.orm import declarative_base

Base = declarative_base()


class Invoice(Base):
    __tablename__ = "Invoice"
    __table_args__ = {"schema": "dbo"}
    invoice_id = Column("InvoiceId", Integer, primary_key=True)
    remarks = Column("Notes", String(500))


def get_invoices(conn: pyodbc.Connection, customer_id: int):
    cur = conn.cursor()
    cur.execute("{CALL dbo.usp_GetInvoices (?, ?)}", customer_id, None)
    return cur.fetchall()


def post_invoice(conn, invoice_id, user_id):
    cur = conn.cursor()
    cur.callproc("usp_PostInvoice", [invoice_id, user_id])


def run(conn, table):
    conn.cursor().execute(f"SELECT COUNT(*) FROM {table}")
