using System.Data;
using Dapper;
using Microsoft.Data.SqlClient;

namespace Acme.Billing.Data;

public class InvoiceRepository
{
    private const string GetInvoicesProc = "dbo.usp_GetInvoices";
    private readonly IDbConnection _db;

    public InvoiceRepository(IDbConnection db) => _db = db;

    public Task<IEnumerable<InvoiceDto>> GetAsync(int customerId, DateTime? from) =>
        _db.QueryAsync<InvoiceDto>("dbo.usp_GetInvoices",
            new { CustomerId = customerId, From = from },
            commandType: CommandType.StoredProcedure);

    public int Post(int invoiceId, int userId)
    {
        using var cmd = new SqlCommand("[dbo].[usp_PostInvoice]", (SqlConnection)_db);
        cmd.CommandType = CommandType.StoredProcedure;
        cmd.Parameters.AddWithValue("@InvoiceId", invoiceId);
        cmd.Parameters.AddWithValue("@UserId", userId);
        return cmd.ExecuteNonQuery();
    }

    public Task<int> Archive(string procName) =>
        _db.ExecuteAsync(procName, commandType: CommandType.StoredProcedure);

    public IEnumerable<InvoiceDto> Legacy(int id) =>
        _db.Query<InvoiceDto>("EXEC dbo.usp_GetInvoices @CustomerId = @id", new { id });
}
