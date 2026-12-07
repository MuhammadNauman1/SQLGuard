from sqlalchemy import Column, DateTime, Integer, Numeric, String
from sqlalchemy.orm import declarative_base

Base = declarative_base()


class Order(Base):
    __tablename__ = "Orders"
    __table_args__ = {"schema": "sales"}

    order_id = Column("OrderId", Integer, primary_key=True)
    order_number = Column("OrderNumber", String(20), nullable=False)
    order_date = Column("OrderDate", DateTime, nullable=False)
    total_amount = Column("TotalAmount", Numeric(18, 2), nullable=False)
    legacy_ref = Column("LegacyRef", String(30))  # reconciled against the old ERP export
