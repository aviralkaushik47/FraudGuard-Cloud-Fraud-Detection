using System.Globalization;
using System.Numerics;
using System.Text.Json;
using FraudGuard.CardTotal;

//reads the limit once at startup so the deployment controls the rule
var configuredLimit = Environment.GetEnvironmentVariable("CARD_TOTAL_LIMIT");
if (!BigInteger.TryParse(configuredLimit, NumberStyles.None, CultureInfo.InvariantCulture, out var limit) ||
    limit < BigInteger.Zero)
{
    throw new InvalidOperationException("Set CARD_TOTAL_LIMIT to a non-negative whole number.");
}

var builder = WebApplication.CreateBuilder(args);
builder.WebHost.UseUrls("http://0.0.0.0:8074");
var app = builder.Build();

app.MapGet("/health", () => Results.Ok(new { status = "ok" }));

app.MapPost("/check", async Task<IResult> (HttpRequest request, CancellationToken cancellationToken) =>
{
    try
    {
        using var body = await JsonDocument.ParseAsync(request.Body, cancellationToken: cancellationToken);
        var root = body.RootElement;
        if (root.ValueKind != JsonValueKind.Object ||
            !root.TryGetProperty("items", out var items) ||
            items.ValueKind != JsonValueKind.String)
        {
            return Results.BadRequest(new { error = "items must be a comma-separated string" });
        }

        //the coordinator uses array positions to match reasons to transactions
        return Results.Ok(new { reasons = CardTotalCheck.GetReasons(items.GetString()!, limit) });
    }
    catch (JsonException)
    {
        return Results.BadRequest(new { error = "Request body must be valid JSON" });
    }
});

app.Run();
