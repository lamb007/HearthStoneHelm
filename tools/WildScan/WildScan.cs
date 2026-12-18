using System.Text.Json;
using SabberStoneCore.Config;
using SabberStoneCore.Model;

// Run the production importer as well as inspecting every referenced card:
// Parse stops at the first invalid hero or unsupported group of cards.
internal static class WildScan
{
    private record Request(int[] Ids, string[] Codes);
    private record Result(int[] Main, int[] Side, int[] Owners, string Error,
        string Code, int? Format, int? Hero, string Identity = null);

    private static Result Inspect(string code, ExperimentMeta meta)
    {
        code = DeckCodeText.FindCode(code, out _);
        var deck = DeckCodeText.TryDecode(code);
        if (deck == null) return new([], [], [], "套牌代码无效", "", null, null);
        string error = null, identity = null;
        try
        {
            // Compare playable lists, preserving multiplicity and sideboard owners
            // while ignoring ordering, cosmetic portraits, labels and format.
            var imported = ImportedDeck.Parse("scan", code, meta);
            var main = imported.Main.Select(card => card.Id).Order(StringComparer.Ordinal);
            var side = imported.Sideboards.SelectMany(pair => pair.Value.Select(id => $"{pair.Key}:{id}"))
                .Order(StringComparer.Ordinal);
            identity = $"{imported.Hero.Class}/{string.Join(",", main)}/{string.Join(",", side)}";
        }
        catch (ArgumentException e)
        {
            error = e.Message;
        }
        return new(deck.Cards.Select(c => c.dbId).ToArray(),
            deck.Sideboards.Select(c => c.dbId).ToArray(),
            deck.Sideboards.Select(c => c.owner).Distinct().ToArray(), error, code, deck.Format, deck.Hero, identity);
    }

    public static void Main()
    {
        var request = JsonSerializer.Deserialize<Request>(Console.OpenStandardInput());
        // Match AutoStoneAdvisor, including its validation of Standard deck codes.
        var meta = ExperimentMeta.Load("black-empire", GenerationFormat.Wild);
        var decks = request.Codes.Select(code => Inspect(code, meta)).ToArray();
        var ids = request.Ids.Concat(decks.SelectMany(d => d.Main.Concat(d.Side).Concat(d.Owners)));
        var cards = ids.Distinct().ToDictionary(id => id, id => Cards.FromAssetId(id)?.Implemented);
        JsonSerializer.Serialize(Console.OpenStandardOutput(), new { meta.Id, cards, decks });
    }
}
