"""Release history of Contoso Retail, used to build a real git repository for the demo.

The files in contoso-retail/ are the current state of `main` (release v2.2). The history
below lists every database commit since v1.0 as *forward* edits; the builder starts from
the current files, undoes the edits in reverse order to recover v1.0, then replays them
commit by commit with the original authors and dates, tags, a feature branch and a merge.

    v1.0  2025-09-15  Omar   initial platform
    v1.1  2025-11-03  Priya  inventory.usp_AdjustStock                          safe
                      Lee    billing.vw_InvoiceExport                           safe
    v2.0  2026-02-02  Omar   sales channel: Orders.Channel, usp_SearchOrders,
                             @Channel inserted before @OrderId OUTPUT           BREAKING
                      Sam    payment references (@Reference appended)          safe
    v2.1  2026-04-20  Priya  [feature/overdue-filter] @DaysOverdue -> @MinDaysOverdue   BREAKING
                      Priya  [feature/overdue-filter] header comment
                      Omar   merge feature/overdue-filter
                      Lee    TaxAmount added to billing.vw_InvoiceExport        safe
    v2.2  2026-06-08  Sam    inventory.StockItems.Sku VARCHAR(40) -> VARCHAR(20) BREAKING
"""
from __future__ import annotations

ADD = "add"  # marks a file created by the commit (content = the file in contoso-retail/)

PROC = "database/procedures"

# Each step: ("commit", author, date, message, [edits]) | ("tag", name) | ("branch", name)
#            | ("checkout", name) | ("merge", author, date, branch)
# edit: (path, old, new) replaces every occurrence of old with new; (path, ADD, None) creates the file.
HISTORY = [
    ("commit", "Omar Haddad", "2025-09-15", "Contoso Retail 1.0: sales, inventory and billing databases", []),
    ("tag", "v1.0"),

    ("commit", "Priya Raman", "2025-10-08", "Add stock adjustment procedure for warehouse counts", [
        (f"{PROC}/inventory/usp_AdjustStock.sql", ADD, None),
    ]),
    ("commit", "Lee Wong", "2025-10-21", "Add invoice export view for finance", [
        ("database/views/billing.vw_InvoiceExport.sql", ADD, None),
    ]),
    ("tag", "v1.1"),

    ("commit", "Omar Haddad", "2026-01-12", "Track the sales channel of each order", [
        ("database/tables/sales.sql",
         "    Status       CHAR(1)           NOT NULL CONSTRAINT DF_Orders_Status DEFAULT ('N'),\n",
         "    Status       CHAR(1)           NOT NULL CONSTRAINT DF_Orders_Status DEFAULT ('N'),\n"
         "    Channel      VARCHAR(10)       NULL,\n"),
        (f"{PROC}/sales/usp_CreateOrder.sql",
         "    @OrderNumber VARCHAR(20),\n    @OrderId     INT OUTPUT",
         "    @OrderNumber VARCHAR(20),\n    @Channel     VARCHAR(10) = NULL,\n    @OrderId     INT OUTPUT"),
        (f"{PROC}/sales/usp_CreateOrder.sql",
         "INSERT INTO sales.Orders (OrderNumber, CustomerId)\n    VALUES (@OrderNumber, @CustomerId);",
         "INSERT INTO sales.Orders (OrderNumber, CustomerId, Channel)\n    VALUES (@OrderNumber, @CustomerId, @Channel);"),
        (f"{PROC}/sales/usp_SearchOrders.sql", ADD, None),
    ]),
    ("commit", "Sam Okafor", "2026-01-27", "Store the payment provider reference", [
        ("database/tables/billing.sql",
         "    Method        VARCHAR(10)   NOT NULL,\n",
         "    Method        VARCHAR(10)   NOT NULL,\n    Reference     VARCHAR(50)   NULL,\n"),
        (f"{PROC}/billing/usp_PostPayment.sql",
         "    @Method    VARCHAR(10)\n",
         "    @Method    VARCHAR(10),\n    @Reference VARCHAR(50) = NULL\n"),
        (f"{PROC}/billing/usp_PostPayment.sql",
         "(InvoiceId, Amount, PaidAt, Method)\n        VALUES (@InvoiceId, @Amount, SYSUTCDATETIME(), @Method);",
         "(InvoiceId, Amount, PaidAt, Method, Reference)\n        VALUES (@InvoiceId, @Amount, SYSUTCDATETIME(), @Method, @Reference);"),
    ]),
    ("tag", "v2.0"),

    ("branch", "feature/overdue-filter"),
    ("commit", "Priya Raman", "2026-03-30", "Make the overdue filter a minimum, rename parameter", [
        (f"{PROC}/billing/usp_GetOutstandingInvoices.sql", "@DaysOverdue", "@MinDaysOverdue"),
    ]),
    ("commit", "Priya Raman", "2026-04-02", "Document usp_GetOutstandingInvoices", [
        (f"{PROC}/billing/usp_GetOutstandingInvoices.sql",
         "CREATE OR ALTER PROCEDURE billing.usp_GetOutstandingInvoices",
         "-- Open invoices at least @MinDaysOverdue days past their due date.\nCREATE OR ALTER PROCEDURE billing.usp_GetOutstandingInvoices"),
    ]),
    ("checkout", "main"),
    ("merge", "Omar Haddad", "2026-04-06", "feature/overdue-filter"),
    ("commit", "Lee Wong", "2026-04-14", "Include tax in the accounting export", [
        ("database/views/billing.vw_InvoiceExport.sql",
         "       i.Amount,\n       i.Status",
         "       i.Amount,\n       i.TaxAmount,\n       i.Status"),
    ]),
    ("tag", "v2.1"),

    ("commit", "Sam Okafor", "2026-05-25", "Normalize SKU length to the 20-character catalogue format", [
        ("database/tables/inventory.sql",
         "    Sku          VARCHAR(40)  NOT NULL,\n    WarehouseId",
         "    Sku          VARCHAR(20)  NOT NULL,\n    WarehouseId"),
    ]),
    ("tag", "v2.2"),
]

# The pull request under review: files in proposed-change/ replace or add files on a branch.
PULL_REQUEST = {
    "branch": "feature/order-api-v3",
    "author": "Sara Ahmed",
    "date": "2026-12-07",
    "message": "Order API v3: customer keys, multi-warehouse reservations, drop LegacyRef",
}
