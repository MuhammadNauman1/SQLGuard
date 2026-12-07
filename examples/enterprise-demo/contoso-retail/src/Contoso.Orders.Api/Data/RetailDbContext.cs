using Microsoft.EntityFrameworkCore;

namespace Contoso.Orders.Api.Data;

public class RetailDbContext(DbContextOptions<RetailDbContext> options) : DbContext(options)
{
    public DbSet<Order> Orders => Set<Order>();
    public DbSet<Customer> Customers => Set<Customer>();
    public DbSet<OrderTotal> OrderTotals => Set<OrderTotal>();

    protected override void OnModelCreating(ModelBuilder b)
    {
        b.Entity<Customer>().ToTable("Customers", "sales").HasKey(c => c.CustomerId);

        b.Entity<Order>(e =>
        {
            e.ToTable("Orders", "sales").HasKey(o => o.OrderId);
            e.Property(o => o.Status).HasMaxLength(1).IsFixedLength();
            e.Property(o => o.ExternalReference).HasColumnName("LegacyRef").HasMaxLength(30);
            e.HasOne(o => o.Customer).WithMany().HasForeignKey(o => o.CustomerId);
        });

        b.Entity<OrderTotal>().HasNoKey().ToView("vw_OrderTotals", "sales");
    }

    /// <summary>Orders imported from the legacy ERP still carry their old reference.</summary>
    public Task<List<Order>> FindByLegacyReferenceAsync(string reference) =>
        Orders.FromSqlInterpolated($"SELECT * FROM sales.Orders WHERE LegacyRef = {reference}").ToListAsync();
}
