namespace Contoso.Orders.Api.Data;

public class Customer
{
    public int CustomerId { get; set; }
    public Guid CustomerKey { get; set; }
    public string Name { get; set; } = "";
    public string? Email { get; set; }
}

public class Order
{
    public int OrderId { get; set; }
    public string OrderNumber { get; set; } = "";
    public int CustomerId { get; set; }
    public DateTime OrderDate { get; set; }
    public string Status { get; set; } = "N";
    public string? Channel { get; set; }
    public decimal TotalAmount { get; set; }
    public string? ExternalReference { get; set; }
    public Customer? Customer { get; set; }
}

public class OrderTotal
{
    public int OrderId { get; set; }
    public string OrderNumber { get; set; } = "";
    public decimal LinesTotal { get; set; }
    public int LineCount { get; set; }
}

public record OrderSummary(int OrderId, string OrderNumber, DateTime OrderDate, string Status, decimal TotalAmount, string CustomerName);
public record OrderLine(string Sku, int Quantity, decimal UnitPrice);
public record Invoice(int InvoiceId, string InvoiceNumber, int OrderId, DateTime IssuedAt, DateTime DueDate,
                      decimal Amount, decimal TaxAmount, string Status, string? Notes);
