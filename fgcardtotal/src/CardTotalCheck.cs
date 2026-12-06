using System.Globalization;
using System.Numerics;

namespace FraudGuard.CardTotal;

public static class CardTotalCheck
{
    public static string?[] GetReasons(string items, BigInteger limit)
    {
        if (string.IsNullOrWhiteSpace(items))
        {
            return [];
        }

        var transactions = items.Split(',');
        var cards = new string?[transactions.Length];
        var totals = new Dictionary<string, BigInteger>(StringComparer.Ordinal);

        //add up each card's amounts before deciding which transactions to flag
        for (var index = 0; index < transactions.Length; index++)
        {
            var parts = transactions[index].Trim().Split('-');
            if (parts.Length != 3 ||
                parts[1].Length != 4 || !parts[1].All(char.IsAsciiDigit) ||
                parts[2].Length != 2 || !parts[2].All(letter => letter is >= 'A' and <= 'Z') ||
                !parts[0].All(char.IsAsciiDigit) ||
                !BigInteger.TryParse(parts[0], NumberStyles.None, CultureInfo.InvariantCulture, out var amount) ||
                amount <= BigInteger.Zero)
            {
                //keep the response slot for this entry without counting its amount
                continue;
            }

            var card = parts[1];
            cards[index] = card;
            totals[card] = totals.GetValueOrDefault(card) + amount;
        }

        //apply the final total to every valid transaction for the card, in request order
        var reasons = new string?[transactions.Length];
        for (var index = 0; index < cards.Length; index++)
        {
            if (cards[index] is { } card && totals[card] > limit)
            {
                reasons[index] = "card total over limit";
            }
        }

        return reasons;
    }
}
