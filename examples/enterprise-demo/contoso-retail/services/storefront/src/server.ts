import express from "express";
import { getOrderSummary, searchOrders, topOrdersByValue } from "./orders.js";
import { getStockLevels } from "./stock.js";

const app = express();
app.get("/orders/:id", async (req, res) => res.json(await getOrderSummary(Number(req.params.id), Number(req.query.customer))));
app.get("/orders", async (req, res) => res.json(await searchOrders(req.query.status as string, req.query.channel as string)));
app.get("/reports/top-orders", async (_req, res) => res.json(await topOrdersByValue()));
app.get("/stock/:sku", async (req, res) => res.json(await getStockLevels(req.params.sku, req.query.warehouse as string)));
app.listen(Number(process.env.PORT ?? 3000));
