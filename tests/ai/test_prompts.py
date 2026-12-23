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


def test_system_prompt_says_what_the_numbers_mean():
    # The AI called professionalism 16 "low", consistency 12 "good" and a 24-year-old "near the end of his prime".
    assert "1-9 low, 10-14 average, 15-20 high" in SYSTEM          # the bands the app colours by (bandClass in app.js)
    assert "Injury proneness is the other way round: 1-6 low risk, 7-11 average, 12-20 high risk" in SYSTEM


def test_system_prompt_ages_match_the_age_curve():
    from backroom.metrics.planning import _curve
    assert "grow until 24, hold their level from 25 to 29 and decline from 30" in SYSTEM
    assert _curve(24) > 0 and _curve(25) == _curve(29) == 0 and _curve(30) < 0


def test_system_prompt_says_how_to_compare_stars():
    assert "never call a player with fewer stars better" in SYSTEM and "best alternative" in SYSTEM


def test_system_prompt_agrees_with_the_data_it_gets():
    assert "unless the squad plan marks his stars ≈" in SYSTEM   # the plan projects own growth past 24
    assert "fitness" not in SYSTEM                               # no fitness numbers are ever sent


def test_system_prompt_wants_a_short_final_answer():
    # A real answer argued with itself ("Wait, let me re-read the table") for 6,800 characters and was cut off mid-row.
    assert "Write only the finished answer" in SYSTEM and "under 400 words" in SYSTEM


def test_counter_brief_lists_every_instruction_name():
    from backroom.ai.prompts import COUNTER_BRIEF, INSTRUCTIONS
    names = [n for group in INSTRUCTIONS.values() for n in group]
    assert "Defensive Line: Much Higher, Higher, Standard, Deeper, Much Deeper" in names
    assert "Cross Engagement: Stop Crosses, Invite Crosses, Standard" in names
    assert "Mark Tighter" in names
    for n in names:
        assert n in COUNTER_BRIEF, n
