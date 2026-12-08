from backroom.ai.context import SLICES
from backroom.ai.prompts import AGENTS, CHIPS, COMPACT_BRIEF, SYSTEM


def test_chip_ids_unique_and_slices_valid():
    ids = [c["id"] for c in CHIPS]
    assert ids == ["squad_audit", "youth", "coaching", "roles", "targets", "contracts", "squad_plan", "office_offers",
                   "foreign_players"] and len(set(ids)) == 9
    for c in CHIPS:
        assert c["label"] and c["question"] and set(c["slices"]) <= set(SLICES)


def test_five_agents_in_order():
    assert [a["id"] for a in AGENTS] == ["tactics", "scout", "youth", "staff", "manager"]
    assert all(a["title"] and a["brief"] for a in AGENTS)


def test_system_prompt_forbids_inventing():
    assert "only" in SYSTEM and "unknown" in SYSTEM
    assert all(a["title"] in COMPACT_BRIEF for a in AGENTS)


def test_ages_come_only_from_the_data():
    from backroom.ai.prompts import SYSTEM
    assert "age column" in SYSTEM and "real-life" in SYSTEM


def test_top_targets_chip_uses_the_shortlist():
    from backroom.ai.prompts import CHIPS
    chip = next(c for c in CHIPS if c["id"] == "targets")
    assert "shortlist" in chip["slices"] and "xi" in chip["slices"]


def test_squad_plan_chip():
    c = next(c for c in CHIPS if c["id"] == "squad_plan")
    assert c["label"] == "Squad plan" and c["slices"] == ["plan", "squad"] and "estimates" in c["question"]


def test_offers_chip_covers_our_own_bids_too():
    # check 1: asking only about bids for our players made the AI explain "we are the buyer" when there were none
    q = next(c for c in CHIPS if c["id"] == "office_offers")["question"]
    assert "for each of our bids" in q and "hold, raise or walk away" in q
