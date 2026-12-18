using System.Text.Json;
using SabberStoneCore.Model;

// Run the production importer as well as inspecting every referenced card:
// Parse stops at the first invalid hero or unsupported group of cards.
internal static class WildScan
{
    private record Request(int[] Ids, string[] Codes);
    private record Result(int[] Main, int[] Side, int[] Owners, string Error);

    private static Result Inspect(string code, ExperimentMeta meta)
    {
        var deck = DeckCodeText.TryDecode(code);
        if (deck == null) return new([], [], [], "套牌代码无效");
        string error = null;
        try
        {
            ImportedDeck.Parse("scan", code, meta);
        }
        catch (ArgumentException e)
        {
            error = e.Message;
        }
        return new(deck.Cards.Select(c => c.dbId).ToArray(),
            deck.Sideboards.Select(c => c.dbId).ToArray(),
            deck.Sideboards.Select(c => c.owner).Distinct().ToArray(), error);
    }

    public static void Main()
    {
        var request = JsonSerializer.Deserialize<Request>(Console.OpenStandardInput());
        // Match AutoStoneAdvisor, including its validation of Standard deck codes.
        var meta = ExperimentMeta.Load("black-empire");
        var decks = request.Codes.Select(code => Inspect(code, meta)).ToArray();
        var ids = request.Ids.Concat(decks.SelectMany(d => d.Main.Concat(d.Side).Concat(d.Owners)));
        var cards = ids.Distinct().ToDictionary(id => id, id => Cards.FromAssetId(id)?.Implemented);
        JsonSerializer.Serialize(Console.OpenStandardOutput(), new { meta.Id, cards, decks });
    }
}
