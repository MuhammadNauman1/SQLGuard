import sql from "mssql";

export const pool = new sql.ConnectionPool(process.env.RETAIL_DB ?? "");
export const ready = pool.connect();
export { sql };
