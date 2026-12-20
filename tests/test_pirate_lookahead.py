"""CPU replay against the live advisor protocol using a local specialist checkpoint."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from scripts.wild_scan import ROOT, read_decks

MODEL = os.environ.get("HELM_PIRATE_PT")
pytestmark = pytest.mark.skipif(not MODEL, reason="set HELM_PIRATE_PT to the Pirate Warrior checkpoint")


@pytest.fixture(scope="module")
def bridge_command():
    exp = ROOT / "hearthpilot/exp"
    data = Path(MODEL).parent / "decks.json"
    code = read_decks(ROOT / "docs/kykz_info.md")["海盗战"]
    catalog = json.loads(data.read_bytes())
    assert catalog["海盗战"] == code
    args = [sys.executable, exp / "autostone_advisor_bridge.py", "--worker",
            exp / "bin/Release/net10.0/Experiment.dll", "--ckpt", MODEL, "--device", "cpu",
            "--decks", data, "--wild-deck", code, "--ev-rerank-top", "4", "--ev-prior-lambda", "0.002"]
    return args


def test_another_wild_warrior_deck_does_not_enable_lookahead(bridge_command):
    args = bridge_command.copy()
    data = Path(args[args.index("--decks") + 1])
    args[args.index("--wild-deck") + 1] = json.loads(data.read_bytes())["奥丁战"]
    result = subprocess.run(args, input="", text=True, stdout=subprocess.PIPE, timeout=60, check=True)
    ready = json.loads(result.stdout.splitlines()[0])
    assert ready["status"] == "ready" and not ready["lookahead"]


@pytest.fixture(scope="module")
def advise(bridge_command):
    args = bridge_command
    code = args[args.index("--wild-deck") + 1]
    cards = {card["id"]: card for card in json.loads((ROOT / "arriver/cards.json").read_bytes())}
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
        try:
            ready = json.loads(proc.stdout.readline())
            assert ready["lookahead"]

            def send(payload):
                print(json.dumps(payload), file=proc.stdin, flush=True)
                result = json.loads(proc.stdout.readline())
                assert result["ok"] and not result.get("warnings"), result
                return result

            def request(hand, *, mana=None, hp=30, armor=0, dead=(), board=(), damaged=(), opponent="MAGE",
                        enemy_board=(), second=False, secrets=0, player_effects=(), client_locked=(), locked=()):
                def entity(i, c):
                    info = cards[c]
                    return dict(entityId=i, cardId=c, cardType=info["type"], cost=info["cost"],
                                attack=info.get("attack", 0), health=info.get("health", 0), startedInDeck=True)

                payload = dict(matchMode="wild", deckCode=code)
                entries = [entity(10 + i, c) for i, c in enumerate(hand)]
                for i in client_locked:
                    entries[i].update(cantPlay=True, clientOnlyLock=True)
                for i in locked:
                    entries[i].update(cantPlay=True)
                if mana is None:
                    payload.update(type="mulligan", hasCoin=len(hand) == 4, opponentClass=opponent, offered=entries)
                else:
                    deck = ready["ownDeckCards"] + ["CFM_637", "JAIL_421", "CAP_106"]
                    for c in [*hand, *dead, *board]:
                        if c != "GAME_005":
                            deck.remove(c)
                    payload.update(type="advise", turn=mana*2 - int(not second), isOwnTurn=True, weWentFirst=not second,
                                   ownHero={"class": "WARRIOR", "entityId": 2, "baseMana": mana},
                                   enemyHero={"class": opponent, "entityId": 3, "damage": 30 - hp, "armor": armor,
                                              "baseMana": mana - int(not second)},
                                   ownHand=entries, ownBoard=[entity(30+i, c) for i, c in enumerate(board)],
                                   enemyBoard=list(enemy_board),
                                   ownPlayerEnchantments=player_effects,
                                   ownDeadMinions=dead, ownDamagedThisTurn=damaged, ownDeckRemaining=sorted(deck),
                                   enemyHandCount=4, enemyDeckCount=24, enemySecretCount=secrets)
                return send(payload)

            request.ready, request.send, request.code = ready, send, code
            yield request
        finally:
            proc.stdin.close()
            proc.wait(timeout=15)


def test_opening_keeps_free_summon_and_ignores_offer_order(advise):
    for hand in [("TOY_518", "DRG_056", "CAP_106"), ("CAP_106", "DRG_056", "TOY_518")]:
        result = advise(hand)
        assert result["openingSearch"] and 1 <= result["openingSamples"] <= 32
        assert {c["CardId"] for c in result["keep"]} == {"TOY_518", "DRG_056"}
    assert not advise(["JAIL_384", "CAP_106", "CAP_102"])["keep"]
    coin = advise(["YOD_022", "NX2_050", "JAIL_421", "JAIL_384"])
    assert {c["CardId"] for c in coin["keep"]} == {"YOD_022", "NX2_050"}


def test_opening_reconsiders_redraw_and_can_keep_a_supported_free_summon(advise):
    # Independent opening samples from seeds 16650182, 16650162 and 16650024.
    assert not advise(["CAP_106", "CAP_103", "GVG_075"])["keep"]
    coin = advise(["CAP_106", "ETC_372", "GVG_075", "JAIL_421"], opponent="PRIEST")
    assert coin["openingSearch"]
    assert not any(c["CardId"] in ("CAP_106", "JAIL_421") for c in coin["keep"])
    supported = ["REV_332", "JAIL_421", "YOD_022"]
    payoff = advise(supported, opponent="PRIEST")
    assert sorted(c["CardId"] for c in payoff["keep"]) == sorted(supported)


def test_cannon_sequence_with_and_without_lethal(advise):
    for hp in (30, 4):
        response = advise(["GVG_075", "NX2_050", "DRG_056"], mana=3, hp=hp,
                          dead=["CFM_637", "CFM_637", "TOY_518", "NX2_050", "DRG_056"])
        assert [s["source"] for s in response["line"][:2]] == ["GVG_075", "NX2_050"]
        assert response["lethal"] == (hp == 4)


def test_two_deck_summons_can_attack(advise):
    for hp in (30, 6):
        response = advise(["YOD_022", "NX2_050", "CAP_106", "JAIL_384", "CAP_102"], mana=2, hp=hp)
        assert [s["source"] for s in response["line"][:4]] == ["YOD_022", "NX2_050", "JAIL_421", "JAIL_421"]
        assert response["lethal"] == (hp == 6)


def test_distinct_damage_history_counts_departed_entities_once(advise):
    # One body on board already damaged. Another minion triggers two hits, one a repeat.
    def check(damaged):
        return advise(["NX2_050", "CAP_106", "JAIL_384"], mana=2, board=["YOD_022"], hp=6,
                      dead=["CFM_637", "CFM_637"], damaged=damaged)["lethal"]

    assert check([30, 101, 102])
    assert not check([30, 101, 101])


def test_same_combo_checks_effective_life_taunt_and_coin(advise):
    hand = ["YOD_022", "NX2_050", "CAP_106", "JAIL_384", "CAP_102"]
    assert not advise(hand, mana=2, hp=6, armor=1)["lethal"]
    blocker = dict(entityId=51, cardId="CS2_179", cost=4, attack=3, health=5, taunt=True)
    assert not advise(hand, mana=2, hp=6, enemy_board=[blocker])["lethal"]
    coin = advise(hand + ["GAME_005"], mana=1, hp=6, second=True)
    assert coin["lethal"]
    sources = [move["source"] for move in coin["line"]]
    assert "GAME_005" in sources[:2] and sources.index("YOD_022") < sources.index("NX2_050")
    assert sources.count("JAIL_421") == 2


def test_existing_board_member_does_not_fall_asleep_again(advise):
    hand = ["YOD_022", "NX2_050", "CAP_106", "JAIL_384", "CAP_102"]
    blocker = dict(entityId=51, cardId="EDR_840t1", cost=3, attack=3, health=5, taunt=True)
    assert advise(hand, mana=2, hp=6, enemy_board=[dict(blocker, dormant=1)])["lethal"]
    assert not advise(hand, mana=2, hp=6, enemy_board=[dict(blocker, alreadyAwake=True)])["lethal"]


def test_position_lock_moves_with_hand_but_intrinsic_lock_stays(advise):
    effects = ["MAW_014e2"]
    blocked = ["CAP_106", "YOD_022", "NX2_050", "JAIL_384"]
    assert advise(blocked, mana=2, hp=6)["lethal"]
    assert not advise(blocked, mana=2, hp=6, player_effects=effects)["lethal"]
    edge = ["YOD_022", "NX2_050", "CAP_106", "JAIL_384"]
    assert advise(edge, mana=2, hp=6, player_effects=effects, client_locked=[1, 2])["lethal"]
    assert not advise(edge, mana=2, hp=6, player_effects=effects, locked=[1])["lethal"]
    assert not advise(edge, mana=2, hp=6, client_locked=[1])["lethal"]


def test_random_cannon_hits_do_not_guarantee_lethal(advise):
    target = dict(entityId=51, cardId="CS2_182", cost=4, attack=4, health=5)
    result = advise(["GVG_075", "NX2_050", "DRG_056"], mana=3, hp=4, enemy_board=[target],
                    dead=["CFM_637", "CFM_637", "TOY_518", "NX2_050", "DRG_056"])
    assert not result["lethal"]


def test_random_attack_triggers_cannot_shorten_a_certain_lethal(advise):
    # With two crew and a 3-attack weapon, 5 damage is guaranteed only
    # when both crew attack before the weapon triggers the random shots.
    def attack(ready, target):
        crew = [dict(entityId=i, cardId="CAP_107t", attack=1, health=1, cost=1,
                     exhausted=not ready, numTurnsInPlay=2 if ready else 0) for i in (97, 98)]
        enemy = dict(entityId=22, cardId="CS2_182", attack=4, health=5, cost=4, numTurnsInPlay=1)
        return advise.send(dict(
            type="advise", matchMode="wild", deckCode=advise.code, turn=12, isOwnTurn=True, weWentFirst=False,
            ownHero={"class": "WARRIOR", "entityId": 6, "baseMana": 6, "usedMana": 6,
                     "weapon": dict(cardId="CAP_103", attack=3, durability=2, damage=1)},
            enemyHero={"class": "WARLOCK", "entityId": 4, "baseMana": 6, "damage": 25},
            ownHand=[], ownBoard=crew, enemyBoard=[enemy] if target else [],
            enemyDeckCount=17, enemyHandCount=3, ownDeckRemaining=["CAP_106", "REV_332", "GVG_075"]))

    assert not attack(ready=False, target=True)["lethal"]
    assert attack(ready=False, target=False)["lethal"]
    certain = attack(ready=True, target=True)
    assert certain["lethal"]
    assert [a["type"] for a in certain["line"]] == ["MINION_ATTACK", "MINION_ATTACK", "HERO_ATTACK"]


def test_a_hidden_secret_prevents_a_guaranteed_lethal_claim(advise):
    assert not advise(["YOD_022", "NX2_050", "CAP_106", "JAIL_384", "CAP_102"],
                      mana=2, hp=6, secrets=1)["lethal"]


def test_short_taunt_line_survives_placement_filtering(advise):
    # Projected observation 18600104 / first seat / action 22. Spending
    # the wrong attacker on the taunt leaves too little damage for face.
    def body(eid, card, atk, hp, pos):
        return dict(entityId=eid, cardId=card, attack=atk, health=hp, zonePosition=pos, numTurnsInPlay=4)

    hand = [("VAC_938", 3), ("ETC_372", 2), ("CAP_104", 2), ("JAIL_421", 4), ("YOD_022", 1)]
    request = dict(type="advise", matchMode="wild", deckCode=advise.code, turn=9, isOwnTurn=True, weWentFirst=True,
                   ownHero={"class":"WARRIOR", "entityId":4, "baseMana":5, "damage":3,
                            "weapon":dict(cardId="CAP_103", attack=3, durability=2, damage=1)},
                   enemyHero={"class":"WARRIOR", "entityId":6, "baseMana":4, "damage":19, "armor":4},
                   ownBoard=[body(24, "TOY_518", 1, 2, 1), body(25, "TOY_518", 2, 2, 2),
                             body(14, "DRG_056", 4, 2, 3), body(8, "CFM_637", 3, 1, 4)],
                   enemyBoard=[dict(body(53, "TID_714", 3, 5, 1), taunt=True, exhausted=True)],
                   ownHand=[dict(entityId=80+i, cardId=c, cost=cost, zonePosition=1+i, startedInDeck=c!="JAIL_421")
                            for i,(c,cost) in enumerate(hand)],
                   enemyDeckCount=22, enemyHandCount=5,
                   ownDeckRemaining="CAP_102 CAP_102 CAP_103 CAP_104 CAP_105 CAP_105 CAP_106 CAP_106 CAP_107 CAP_107 DRG_056 GVG_075 GVG_075 JAIL_384 JAIL_421 NX2_050 NX2_050 REV_332 REV_332 VAC_938 YOD_022".split())
    result = advise.send(request)
    assert result["lethal"]
    assert any(step["targetEntityId"] == 53 for step in result["line"])
    assert any(step["targetEntityId"] == 6 for step in result["line"])


def test_patches_in_hand_can_supply_an_extra_body_for_the_trigger(advise):
    # A rare keep in deal 16050724. One Patches is still in the deck and
    # the Brigand jumps out for free. Playing the second Patches supplies body four.
    hand = ["YOD_022", "DRG_056", "CFM_637", "CAP_103", "JAIL_384", "GAME_005"]
    result = advise(hand, mana=1, hp=6, opponent="PALADIN", second=True)
    assert result["lethal"]
    sources = [move["source"] for move in result["line"]]
    assert sources.index("YOD_022") < sources.index("CFM_637")
    assert "GAME_005" in sources[:2] and sources.count("JAIL_421") == 2


@pytest.mark.parametrize("copies, labelled", [(2, True), (3, True), (3, False)],
                         ids=["incomplete", "complete", "anonymous"])
def test_anonymous_starting_copies_from_power_log_can_charge(advise, copies, labelled):
    from hearthpilot.client.power_log_parser import PowerLogTracker
    data = advise.ready
    tracker = PowerLogTracker("海盗战", data["ownDeckCards"], advise.code, match_mode="wild")
    tracker.opening_shuffles = data["openingShuffles"]

    def power(*lines):
        for line in lines:
            tracker.feed_line("D 00:00:00 GameState.DebugPrintPower() - " + line)

    def entity(eid, card, player, zone, kind, **stats):
        power(f"FULL_ENTITY - Creating ID={eid} CardID={card}", f"tag=CONTROLLER value={player}",
              f"tag=ZONE value={zone}", f"tag=CARDTYPE value={kind}",
              *(f"tag={key} value={value}" for key, value in stats.items()))

    power("CREATE_GAME", "GameEntity EntityID=1", "tag=TURN value=0",
          "Player EntityID=2 PlayerID=1 GameAccountId=[hi=0 lo=1]",
          "tag=HERO_ENTITY value=11", "tag=RESOURCES value=2", "tag=FIRST_PLAYER value=1",
          "Player EntityID=3 PlayerID=2 GameAccountId=[hi=0 lo=2]",
          "tag=HERO_ENTITY value=12", "tag=RESOURCES value=1")
    entity(11, "HERO_01", 1, "PLAY", "HERO", HEALTH=30)
    entity(12, "HERO_08", 2, "PLAY", "HERO", HEALTH=30, DAMAGE=24)
    cards = {c["id"]: c for c in json.loads((ROOT / "arriver/cards.json").read_bytes())}
    for i, cid in enumerate(["YOD_022", "NX2_050", "CAP_106", "JAIL_384" if labelled else "CAP_103", "CAP_102"]):
        c = cards[cid]
        entity(20+i, cid, 1, "HAND", c["type"], ZONE_POSITION=i+1, COST=c["cost"],
               ATK=c.get("attack", 0), HEALTH=c.get("health", 0))
    for i in range(25):
        entity(30+i, "", 1, "DECK", "INVALID")
    power("TAG_CHANGE Entity=GameEntity tag=STEP value=BEGIN_MULLIGAN",
          "TAG_CHANGE Entity=2 tag=MULLIGAN_STATE value=DONE",
          "TAG_CHANGE Entity=3 tag=MULLIGAN_STATE value=DONE")
    # The unlabelled case still has the source in the deck.
    if labelled:
        power("BLOCK_START BlockType=TRIGGER Entity=23 EffectCardId= EffectIndex=-1 Target=0 "
              "SubOption=-1 TriggerKeyword=START_OF_GAME_KEYWORD")
    else:
        power("BLOCK_START BlockType=TRIGGER Entity=30 EffectCardId= EffectIndex=-1 Target=0 SubOption=-1")
    for i in range(copies):
        entity(60+i, "", 1, "DECK", "INVALID")
    power("BLOCK_END", "TAG_CHANGE Entity=2 tag=CURRENT_PLAYER value=1",
          "TAG_CHANGE Entity=GameEntity tag=TURN value=3",
          "TAG_CHANGE Entity=GameEntity tag=STEP value=MAIN_ACTION")
    request = tracker.build_advise_request()
    assert len(request["ownDeckRemaining"]) == 25 + copies
    if copies < 3:
        assert not request["ownDeckGenerated"] and not advise.send(request)["lethal"]
        return
    assert sorted(request["ownDeckGenerated"]) == ["CAP_106", "CFM_637", "JAIL_421"]
    # Reconstruct the same log without the inferred group as a negative control.
    tracker.opening_shuffles = {}
    assert not advise.send(tracker.build_advise_request())["lethal"]
    result = advise.send(request)
    assert result["lethal"]
    assert [s["source"] for s in result["line"][:4]] == ["YOD_022", "NX2_050", "JAIL_421", "JAIL_421"]


def test_attack_block_without_counter_cannot_create_a_second_lethal(advise):
    from hearthpilot.client.power_log_parser import PowerLogTracker
    tracker = PowerLogTracker("海盗战", advise.ready["ownDeckCards"], advise.code, match_mode="wild")
    tracker.lookahead = True

    def power(*lines):
        for line in lines:
            tracker.feed_line("D 00:00:00 GameState.DebugPrintPower() - " + line)

    power("CREATE_GAME", "GameEntity EntityID=1", "tag=TURN value=0",
          "Player EntityID=2 PlayerID=1 GameAccountId=[hi=0 lo=1]",
          "tag=HERO_ENTITY value=11", "tag=RESOURCES value=2", "tag=RESOURCES_USED value=2",
          "tag=FIRST_PLAYER value=1", "Player EntityID=3 PlayerID=2 GameAccountId=[hi=0 lo=2]",
          "tag=HERO_ENTITY value=12", "tag=RESOURCES value=1")
    for pid, card in enumerate(["HERO_01", "HERO_08"], 1):
        power(f"FULL_ENTITY - Creating ID={10+pid} CardID={card}", f"tag=CONTROLLER value={pid}",
              "tag=ZONE value=PLAY", "tag=CARDTYPE value=HERO", "tag=HEALTH value=30")
    power("TAG_CHANGE Entity=12 tag=DAMAGE value=27",
          "TAG_CHANGE Entity=2 tag=CURRENT_PLAYER value=1", "TAG_CHANGE Entity=GameEntity tag=TURN value=3",
          "TAG_CHANGE Entity=GameEntity tag=STEP value=MAIN_ACTION",
          "FULL_ENTITY - Creating ID=21 CardID=JAIL_421", "tag=CONTROLLER value=1", "tag=ZONE value=PLAY",
          "tag=CARDTYPE value=MINION", "tag=ZONE_POSITION value=1", "tag=CHARGE value=1", "tag=ATK value=3",
          "tag=HEALTH value=3", "tag=NUM_TURNS_IN_PLAY value=0", "tag=NUM_ATTACKS_THIS_TURN value=0")
    assert advise.send(tracker.build_advise_request())["lethal"]
    power("BLOCK_START BlockType=ATTACK Entity=21 EffectCardId= EffectIndex=-1 Target=12 SubOption=-1",
          "TAG_CHANGE Entity=21 tag=ATTACKING value=1", "TAG_CHANGE Entity=21 tag=ATTACKING value=0",
          "TAG_CHANGE Entity=21 tag=EXHAUSTED value=1", "BLOCK_END")
    req = tracker.build_advise_request()
    assert req["ownBoard"][0]["attacksThisTurn"] == 1
    spent = advise.send(req)
    assert not spent["lethal"] and not any(move["source"] == "JAIL_421" for move in spent["line"])
