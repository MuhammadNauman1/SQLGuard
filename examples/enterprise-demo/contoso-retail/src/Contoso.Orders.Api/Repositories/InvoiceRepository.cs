using System.Data;
using Contoso.Orders.Api.Data;
using Dapper;

namespace Contoso.Orders.Api.Repositories;

public class InvoiceRepository(IDbConnection db)
{
    private const string GetInvoiceProc = "billing.usp_GetInvoice";

    public async Task<int> CreateAsync(int orderId, int dueDays, string? notes)
    {
        var p = new DynamicParameters(new { OrderId = orderId, DueDays = dueDays, Notes = notes });
        p.Add("@InvoiceId", dbType: DbType.Int32, direction: ParameterDirection.Output);
        await db.ExecuteAsync("billing.usp_CreateInvoice", p, commandType: CommandType.StoredProcedure);
        return p.Get<int>("@InvoiceId");
    }

    public async Task<Invoice?> GetAsync(int invoiceId)
    {
        using var grid = await db.QueryMultipleAsync(GetInvoiceProc, new { InvoiceId = invoiceId },
            commandType: CommandType.StoredProcedure);
        return await grid.ReadSingleOrDefaultAsync<Invoice>();
    }
}
