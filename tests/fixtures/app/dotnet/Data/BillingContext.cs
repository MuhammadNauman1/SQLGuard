using Microsoft.EntityFrameworkCore;

namespace Acme.Billing.Data;

public class BillingContext : DbContext
{
    public DbSet<Invoice> Invoices => Set<Invoice>();

    protected override void OnModelCreating(ModelBuilder b)
    {
        b.Entity<Invoice>().ToTable("Invoice", "dbo");
        b.Entity<Invoice>().Property(i => i.Remarks).HasColumnName("Notes");
    }

    public Task<List<Invoice>> Overdue() =>
        Invoices.FromSqlRaw("SELECT InvoiceId, Total, Notes FROM dbo.Invoice WHERE DueDate < GETDATE()").ToListAsync();
}

public class Invoice
{
    public int InvoiceId { get; set; }
    public string? Remarks { get; set; }
}
