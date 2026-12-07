import { pool, ready, sql } from "./db.js";

export async function getStockLevels(sku?: string, warehouseCode?: string) {
  await ready;
  const result = await pool.request()
    .input("Sku", sql.VarChar(20), sku ?? null)
    .input("WarehouseCode", sql.Char(4), warehouseCode ?? null)
    .execute("inventory.usp_GetStockLevels");
  return result.recordset.map((r: any) => ({ sku: r.Sku, warehouse: r.WarehouseCode, available: r.Available }));
}
