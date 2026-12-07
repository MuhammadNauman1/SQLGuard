import { pool, ready, sql } from "./db.js";

export async function getOrderSummary(orderId: number, customerId: number) {
  await ready;
  const result = await pool.request()
    .input("OrderId", sql.Int, orderId)
    .input("CustomerId", sql.Int, customerId)
    .execute("sales.usp_GetOrderSummary");
  const [summary, lines] = result.recordsets as any[];
  return { summary: summary[0], lines };
}

export async function searchOrders(status?: string, channel?: string) {
  await ready;
  const result = await pool.request()
    .input("Status", sql.Char(1), status ?? null)
    .input("Channel", sql.VarChar(10), channel ?? null)
    .input("Top", sql.Int, 50)
    .execute("sales.usp_SearchOrders");
  return result.recordset;
}

export async function topOrdersByValue() {
  await ready;
  const result = await pool.request().query(
    "SELECT TOP (20) OrderNumber, LinesTotal, LineCount FROM sales.vw_OrderTotals ORDER BY LinesTotal DESC");
  return result.recordset;
}
