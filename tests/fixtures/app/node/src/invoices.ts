import sql from "mssql";
import { knex } from "./db";

export async function getInvoices(pool: sql.ConnectionPool, customerId: number) {
  const result = await pool.request()
    .input("CustomerId", sql.Int, customerId)
    .input("Status", sql.Char(1), "P")
    .execute("dbo.usp_GetInvoices");
  return result.recordset;
}

export function openInvoices() {
  return knex("Invoice").withSchema("dbo").where({ Status: "O" }).select("InvoiceId", "Notes");
}

export async function runNamed(pool: sql.ConnectionPool, procName: string) {
  return pool.request().execute(procName);
}
