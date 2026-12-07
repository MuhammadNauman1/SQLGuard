using Contoso.Orders.Api.Data;
using Contoso.Orders.Api.Endpoints;
using Contoso.Orders.Api.Repositories;
using Microsoft.Data.SqlClient;
using Microsoft.EntityFrameworkCore;
using System.Data;

var builder = WebApplication.CreateBuilder(args);
var connectionString = builder.Configuration.GetConnectionString("Retail")!;

builder.Services.AddDbContext<RetailDbContext>(o => o.UseSqlServer(connectionString));
builder.Services.AddScoped<IDbConnection>(_ => new SqlConnection(connectionString));
builder.Services.AddScoped<OrderRepository>();
builder.Services.AddScoped<InvoiceRepository>();

var app = builder.Build();
app.MapOrderEndpoints();
app.MapInvoiceEndpoints();
app.Run();
