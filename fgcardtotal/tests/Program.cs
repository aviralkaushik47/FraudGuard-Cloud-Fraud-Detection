using FraudGuard.CardTotal;

const string flag = "card total over limit";

ExpectReasons("Just below the limit", "4200-1234-UK,4199-1234-DE", 8400, [null, null]);
ExpectReasons("Exactly at the limit", "4200-1234-UK,4200-1234-DE", 8400, [null, null]);

//an unrelated card stays clear even when it appears between flagged transactions
ExpectReasons("Just over the limit", "4200-1234-UK,90-8888-FR,4201-1234-DE", 8400, [flag, null, flag]);
ExpectReasons("Invalid amounts do not count", "4200-1234-UK,abc-1234-DE,4200-1234-DE,0-1234-UK", 8400,
    [null, null, null, null]);
ExpectReasons("Card IDs keep leading zeros", "4200-0123-UK, 4201-0123-DE ,4200-1234-FR", 8400,
    [flag, flag, null]);
ExpectReasons("Whole numbers larger than 64 bits", "999999999999999999999-1234-UK,1-1234-DE", 8400,
    [flag, flag]);
ExpectReasons("The rule uses the supplied limit", "5-1234-UK,6-1234-DE", 10, [flag, flag]);
ExpectReasons("Totals are fresh for the next batch", "4200-1234-UK", 8400, [null]);
ExpectReasons("Empty batch", "", 8400, []);

Console.WriteLine("Card Total unit tests passed");

static void ExpectReasons(string name, string items, int limit, string?[] expected)
{
    var actual = CardTotalCheck.GetReasons(items, limit);
    if (!actual.SequenceEqual(expected))
    {
        throw new InvalidOperationException($"{name} failed. Got {System.Text.Json.JsonSerializer.Serialize(actual)}.");
    }
}
