using System.Data;
using Contoso.Orders.Api.Data;
using Dapper;
using Microsoft.Data.SqlClient;

namespace Contoso.Orders.Api.Repositories;

public class OrderRepository(IDbConnection db)
{
    public async Task<int> CreateAsync(int customerId, string orderNumber, string? channel)
    {
        var p = new DynamicParameters();
        p.Add("@CustomerId", customerId);
        p.Add("@OrderNumber", orderNumber);
        p.Add("@Channel", channel);
        p.Add("@OrderId", dbType: DbType.Int32, direction: ParameterDirection.Output);
        await db.ExecuteAsync("sales.usp_CreateOrder", p, commandType: CommandType.StoredProcedure);
        return p.Get<int>("@OrderId");
    }

    public async Task<(OrderSummary? Summary, List<OrderLine> Lines)> GetSummaryAsync(int orderId, int customerId)
    {
        using var grid = await db.QueryMultipleAsync("sales.usp_GetOrderSummary",
            new { OrderId = orderId, CustomerId = customerId },
            commandType: CommandType.StoredProcedure);
        var summary = await grid.ReadSingleOrDefaultAsync<OrderSummary>();
        var lines = (await grid.ReadAsync<OrderLine>()).ToList();
        return (summary, lines);
    }

    public Task<IEnumerable<Order>> GetCustomerOrdersAsync(int customerId, DateTime? from) =>
        db.QueryAsync<Order>("sales.usp_GetCustomerOrders",
            new { CustomerId = customerId, From = from },
            commandType: CommandType.StoredProcedure);

    public async Task CancelAsync(int orderId, string reason)
    {
        await using var cmd = new SqlCommand("sales.usp_CancelOrder", (SqlConnection)db);
        cmd.CommandType = CommandType.StoredProcedure;
        cmd.Parameters.AddWithValue("@OrderId", orderId);
        cmd.Parameters.AddWithValue("@Reason", reason);
        if (db.State != ConnectionState.Open) await ((SqlConnection)db).OpenAsync();
        await cmd.ExecuteNonQueryAsync();
    }
}
