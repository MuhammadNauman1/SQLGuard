package com.contoso.fulfillment;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

@Repository
public class StockAdjustmentRepository {
    private final JdbcTemplate jdbc;

    public StockAdjustmentRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public void adjust(String sku, int warehouseId, int delta, String reason) {
        jdbc.update("EXEC inventory.usp_AdjustStock @Sku = ?, @WarehouseId = ?, @Delta = ?, @Reason = ?",
                sku, warehouseId, delta, reason);
    }
}
