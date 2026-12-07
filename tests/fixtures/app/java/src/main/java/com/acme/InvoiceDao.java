package com.acme;

import java.sql.CallableStatement;
import java.sql.Connection;
import org.springframework.jdbc.core.simple.SimpleJdbcCall;
import org.springframework.jdbc.core.namedparam.MapSqlParameterSource;

public class InvoiceDao {
    private final Connection conn;
    private final SimpleJdbcCall postCall;

    public InvoiceDao(Connection conn, javax.sql.DataSource ds) {
        this.conn = conn;
        this.postCall = new SimpleJdbcCall(ds).withSchemaName("dbo").withProcedureName("usp_PostInvoice");
    }

    public void load(int customerId) throws Exception {
        try (CallableStatement cs = conn.prepareCall("{call dbo.usp_GetInvoices(?, ?)}")) {
            cs.setInt(1, customerId);
            cs.setNull(2, java.sql.Types.DATE);
            cs.execute();
        }
    }

    public void post(int invoiceId, int userId) {
        postCall.execute(new MapSqlParameterSource()
            .addValue("InvoiceId", invoiceId)
            .addValue("UserId", userId));
    }
}
