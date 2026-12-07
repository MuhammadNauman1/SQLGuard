using Contoso.Orders.Api.Data;
using Contoso.Orders.Api.Repositories;
using Microsoft.EntityFrameworkCore;

namespace Contoso.Orders.Api.Endpoints;

public static class OrderEndpoints
{
    public static void MapOrderEndpoints(this WebApplication app)
    {
        var g = app.MapGroup("/api/orders");

        g.MapPost("/", async (CreateOrderRequest r, OrderRepository repo) =>
            Results.Created($"/api/orders/{await repo.CreateAsync(r.CustomerId, r.OrderNumber, r.Channel)}", null));

        g.MapGet("/{orderId:int}", async (int orderId, int customerId, OrderRepository repo) =>
        {
            var (summary, lines) = await repo.GetSummaryAsync(orderId, customerId);
            return summary is null ? Results.NotFound() : Results.Ok(new { summary, lines });
        });

        g.MapGet("/customer/{customerId:int}", (int customerId, DateTime? from, OrderRepository repo) =>
            repo.GetCustomerOrdersAsync(customerId, from));

        g.MapPost("/{orderId:int}/cancel", async (int orderId, CancelRequest r, OrderRepository repo) =>
        {
            await repo.CancelAsync(orderId, r.Reason);
            return Results.NoContent();
        });

        g.MapGet("/totals", (RetailDbContext db) => db.OrderTotals.OrderByDescending(t => t.LinesTotal).Take(50).ToListAsync());
        g.MapGet("/legacy/{reference}", (string reference, RetailDbContext db) => db.FindByLegacyReferenceAsync(reference));
    }
}

public record CreateOrderRequest(int CustomerId, string OrderNumber, string? Channel);
public record CancelRequest(string Reason);
