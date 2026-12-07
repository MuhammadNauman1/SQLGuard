using Contoso.Orders.Api.Repositories;

namespace Contoso.Orders.Api.Endpoints;

public static class InvoiceEndpoints
{
    public static void MapInvoiceEndpoints(this WebApplication app)
    {
        var g = app.MapGroup("/api/invoices");
        g.MapPost("/", async (CreateInvoiceRequest r, InvoiceRepository repo) =>
        {
            if (r.Notes is { Length: > 200 }) return Results.BadRequest("Notes are limited to 200 characters.");
            return Results.Ok(await repo.CreateAsync(r.OrderId, r.DueDays ?? 30, r.Notes));
        });
        g.MapGet("/{invoiceId:int}", async (int invoiceId, InvoiceRepository repo) =>
            await repo.GetAsync(invoiceId) is { } inv ? Results.Ok(inv) : Results.NotFound());
    }
}

public record CreateInvoiceRequest(int OrderId, int? DueDays, string? Notes);
