package com.contoso.fulfillment;

import java.sql.CallableStatement;
import java.sql.Connection;
import java.sql.SQLException;
import java.sql.Types;
import javax.sql.DataSource;
import org.springframework.jdbc.core.simple.SimpleJdbcCall;
import org.springframework.stereotype.Repository;

@Repository
public class StockReservationDao {
    private final DataSource dataSource;
    private final SimpleJdbcCall releaseCall;

    public StockReservationDao(DataSource dataSource) {
        this.dataSource = dataSource;
        this.releaseCall = new SimpleJdbcCall(dataSource).withSchemaName("inventory").withProcedureName("usp_ReleaseStock");
    }

    /** Reserves stock for one order line and returns the reservation id. */
    public long reserve(int orderId, String sku, int quantity) throws SQLException {
        try (Connection c = dataSource.getConnection();
             CallableStatement cs = c.prepareCall("{call inventory.usp_ReserveStock(?, ?, ?, ?)}")) {
            cs.setInt(1, orderId);
            cs.setString(2, sku);
            cs.setInt(3, quantity);
            cs.registerOutParameter(4, Types.BIGINT);
            cs.execute();
            return cs.getLong(4);
        }
    }

    public void release(int orderId) {
        releaseCall.execute(java.util.Map.of("OrderId", orderId));
    }
}
