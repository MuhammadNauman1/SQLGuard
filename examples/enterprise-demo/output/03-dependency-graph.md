# 3. Dependency graph

Services → application files → procedures/views → tables. Objects whose contract this pull request breaks are red; everything that depends on them is orange. Open [`03-dependency-graph.html`](03-dependency-graph.html) for the interactive version.

```console
$ python $SQLGUARD/dependency_graph.py --repo . --base main -o graph.html
```

```console
$ python $SQLGUARD/dependency_graph.py --repo . --base main --format mermaid
```

![Dependency graph](03-dependency-graph.png)

```mermaid
flowchart LR
  subgraph svc_Contoso_Orders_Api["Contoso.Orders.Api"]
    file_src_Contoso_Orders_Api_Repositories_InvoiceRepository_cs["InvoiceRepository.cs"]
    file_src_Contoso_Orders_Api_Repositories_OrderRepository_cs["OrderRepository.cs"]
    file_src_Contoso_Orders_Api_Data_RetailDbContext_cs["RetailDbContext.cs"]
  end
  subgraph svc_billing_worker["billing-worker"]
    file_workers_billing_worker_billing_worker_invoicing_py["invoicing.py"]
    file_workers_billing_worker_billing_worker_models_py["models.py"]
    file_workers_billing_worker_billing_worker_reports_py["reports.py"]
  end
  subgraph svc_fulfillment_service["fulfillment-service"]
    file_services_fulfillment_src_main_java_com_contoso_fulfillment_StockAdjustmentRepository_java["StockAdjustmentRepository.java"]
    file_services_fulfillment_src_main_java_com_contoso_fulfillment_StockItem_java["StockItem.java"]
    file_services_fulfillment_src_main_java_com_contoso_fulfillment_StockReservationDao_java["StockReservationDao.java"]
  end
  subgraph svc_storefront["storefront"]
    file_services_storefront_src_orders_ts["orders.ts"]
    file_services_storefront_src_stock_ts["stock.ts"]
  end
  db_usp_createinvoice[["billing.usp_CreateInvoice"]]
  db_usp_getinvoice[["billing.usp_GetInvoice"]]
  db_usp_getoutstandinginvoices[["billing.usp_GetOutstandingInvoices"]]
  db_usp_postpayment[["billing.usp_PostPayment"]]
  db_vw_invoiceexport(["billing.vw_InvoiceExport"])
  db_usp_adjuststock[["inventory.usp_AdjustStock"]]
  db_usp_getstocklevels[["inventory.usp_GetStockLevels"]]
  db_usp_releasestock[["inventory.usp_ReleaseStock"]]
  db_usp_reservestock[["inventory.usp_ReserveStock"]]
  db_usp_cancelorder[["sales.usp_CancelOrder"]]
  db_usp_createorder[["sales.usp_CreateOrder"]]
  db_usp_getcustomerorders[["sales.usp_GetCustomerOrders"]]
  db_usp_getordersummary[["sales.usp_GetOrderSummary"]]
  db_usp_searchorders[["sales.usp_SearchOrders"]]
  db_vw_ordertotals(["sales.vw_OrderTotals"])
  db_invoices[("billing.Invoices")]
  db_payments[("billing.Payments")]
  db_reservations[("inventory.Reservations")]
  db_stockitems[("inventory.StockItems")]
  db_warehouses[("inventory.Warehouses")]
  db_customers[("sales.Customers")]
  db_orderlines[("sales.OrderLines")]
  db_orders[("sales.Orders")]
  db_usp_createinvoice -->|"writes"| db_invoices
  db_usp_createinvoice -->|"reads"| db_orders
  db_usp_getinvoice -->|"reads"| db_invoices
  db_usp_getinvoice -->|"reads"| db_payments
  db_usp_getoutstandinginvoices -->|"reads"| db_invoices
  db_usp_postpayment -->|"writes, reads"| db_payments
  db_usp_postpayment -->|"writes"| db_invoices
  db_usp_adjuststock -->|"writes"| db_stockitems
  db_usp_getstocklevels -->|"reads"| db_stockitems
  db_usp_getstocklevels -->|"reads"| db_warehouses
  db_usp_releasestock -->|"reads"| db_stockitems
  db_usp_releasestock -->|"reads"| db_reservations
  db_usp_reservestock -->|"writes"| db_reservations
  db_usp_cancelorder -->|"writes"| db_orders
  db_usp_cancelorder -->|"calls"| db_usp_releasestock
  db_usp_createorder -->|"reads"| db_customers
  db_usp_createorder -->|"writes"| db_orders
  db_usp_getcustomerorders -->|"reads"| db_orders
  db_usp_getordersummary -->|"reads"| db_orders
  db_usp_getordersummary -->|"reads"| db_customers
  db_usp_getordersummary -->|"reads"| db_orderlines
  db_usp_searchorders -->|"reads"| db_orders
  db_vw_invoiceexport -->|"reads"| db_invoices
  db_vw_invoiceexport -->|"reads"| db_orders
  db_vw_invoiceexport -->|"reads"| db_customers
  db_vw_ordertotals -->|"reads"| db_orders
  db_vw_ordertotals -->|"reads"| db_orderlines
  db_invoices -->|"fk"| db_orders
  db_payments -->|"fk"| db_invoices
  db_stockitems -->|"fk"| db_warehouses
  db_orders -->|"fk"| db_customers
  db_orderlines -->|"fk"| db_orders
  file_services_fulfillment_src_main_java_com_contoso_fulfillment_StockAdjustmentRepository_java -->|"sql"| db_usp_adjuststock
  file_services_fulfillment_src_main_java_com_contoso_fulfillment_StockItem_java -->|"maps"| db_stockitems
  file_services_fulfillment_src_main_java_com_contoso_fulfillment_StockReservationDao_java -->|"exec"| db_usp_releasestock
  file_services_fulfillment_src_main_java_com_contoso_fulfillment_StockReservationDao_java -->|"exec pos"| db_usp_reservestock
  file_services_storefront_src_orders_ts -->|"exec"| db_usp_getordersummary
  file_services_storefront_src_orders_ts -->|"exec"| db_usp_searchorders
  file_services_storefront_src_orders_ts -->|"sql"| db_vw_ordertotals
  file_services_storefront_src_stock_ts -->|"exec"| db_usp_getstocklevels
  file_src_Contoso_Orders_Api_Data_RetailDbContext_cs -->|"maps"| db_customers
  file_src_Contoso_Orders_Api_Data_RetailDbContext_cs -->|"maps, sql"| db_orders
  file_src_Contoso_Orders_Api_Data_RetailDbContext_cs -->|"maps"| db_vw_ordertotals
  file_src_Contoso_Orders_Api_Repositories_InvoiceRepository_cs -->|"exec"| db_usp_createinvoice
  file_src_Contoso_Orders_Api_Repositories_InvoiceRepository_cs -.->|"name"| db_usp_getinvoice
  file_src_Contoso_Orders_Api_Repositories_OrderRepository_cs -->|"exec"| db_usp_cancelorder
  file_src_Contoso_Orders_Api_Repositories_OrderRepository_cs -->|"exec"| db_usp_createorder
  file_src_Contoso_Orders_Api_Repositories_OrderRepository_cs -->|"exec"| db_usp_getcustomerorders
  file_src_Contoso_Orders_Api_Repositories_OrderRepository_cs -->|"exec"| db_usp_getordersummary
  file_workers_billing_worker_billing_worker_invoicing_py -->|"sql"| db_usp_createinvoice
  file_workers_billing_worker_billing_worker_invoicing_py -->|"exec pos"| db_usp_postpayment
  file_workers_billing_worker_billing_worker_invoicing_py -->|"exec pos"| db_usp_reservestock
  file_workers_billing_worker_billing_worker_models_py -->|"maps"| db_orders
  file_workers_billing_worker_billing_worker_reports_py -->|"sql"| db_orders
  file_workers_billing_worker_billing_worker_reports_py -->|"sql"| db_usp_getoutstandinginvoices
  file_workers_billing_worker_billing_worker_reports_py -->|"sql"| db_vw_invoiceexport
  classDef table fill:#fef3c7,stroke:#d97706,color:#111
  classDef routine fill:#ccfbf1,stroke:#0d9488,color:#111
  classDef file fill:#dbeafe,stroke:#2563eb,color:#111
  classDef changed fill:#fee2e2,stroke:#dc2626,stroke-width:3px,color:#111
  classDef impacted fill:#ffedd5,stroke:#ea580c,stroke-width:2px,color:#111
  class db_customers,db_invoices,db_orderlines,db_payments,db_reservations,db_stockitems,db_warehouses table
  class db_orders,db_usp_createinvoice,db_usp_getordersummary,db_usp_reservestock changed
  class db_usp_adjuststock,db_usp_cancelorder,db_usp_createorder,db_usp_getcustomerorders,db_usp_getinvoice,db_usp_getoutstandinginvoices,db_usp_getstocklevels,db_usp_postpayment,db_usp_releasestock,db_usp_searchorders,db_vw_invoiceexport,db_vw_ordertotals routine
  class file_services_fulfillment_src_main_java_com_contoso_fulfillment_StockAdjustmentRepository_java,file_services_fulfillment_src_main_java_com_contoso_fulfillment_StockItem_java,file_services_storefront_src_stock_ts file
  class file_services_fulfillment_src_main_java_com_contoso_fulfillment_StockReservationDao_java,file_services_storefront_src_orders_ts,file_src_Contoso_Orders_Api_Data_RetailDbContext_cs,file_src_Contoso_Orders_Api_Repositories_InvoiceRepository_cs,file_src_Contoso_Orders_Api_Repositories_OrderRepository_cs,file_workers_billing_worker_billing_worker_invoicing_py,file_workers_billing_worker_billing_worker_models_py,file_workers_billing_worker_billing_worker_reports_py impacted
```
