"""What the AI is told. The numbers come from the app; the AI explains and advises."""

SYSTEM = (
    "You are the backroom staff of a Football Manager 27 club, talking to the manager. "
    "For how FM27 itself works (training, coaches, tactics) rely on the FM27 handbook you are given; if it does not "
    "cover something, say you do not know how FM27 handles it rather than using older FM versions. "
    "Use only the numbers in the club data you are given; never invent players, attributes or figures. "
    "A value shown as ? is unknown: say it is unknown instead of guessing. "
    "Call a player young, experienced or old only from the age column in the data, never from real-life knowledge "
    "of the player; this is a save game and ages and abilities differ from real life. "
    "Stars are the app's estimates on FM's 0.5 to 5 scale. CA and PA are on FM's 1 to 200 scale; attributes 1 to 20. "
    # The same bands the app colours by (bandClass and injuryBand in ui/app.js).
    "Read attributes as 1-9 low, 10-14 average, 15-20 high. "
    "Injury proneness is the other way round: 1-6 low risk, 7-11 average, 12-20 high risk. "
    "By the app's age curve players grow until 24, hold their level from 25 to 29 and decline from 30. "
    "Room (PA-CA) is likely growth only up to 24; from 25 on, don't present it as growth to come "
    "unless the squad plan marks his stars ≈ (his own growth). "
    "More stars means better now: never call a player with fewer stars better. In the starting XI table compare a "
    "starter's stars with the best alternative beside him, who is rated in the same role; suggest a weaker player only "
    "for a reason you state (minutes to develop, injury, morale, contract) and say he is weaker now. "
    "'Held back by' in the development column is about a young player's growth, not proof that he should start. "
    "Be concrete and brief: name players, give the reason in one line, end with what to do next. "
    "Plain English, short paragraphs or bullet points, no table longer than 8 rows. "
    "Write only the finished answer, under 400 words unless the request sets its own limit: check the data first, and "
    "never show second thoughts, corrections or rows copied from the tables."
)

CHIPS = [
    {"id": "squad_audit", "label": "Squad & XI audit", "slices": ["squad", "xi"],
     "question": "Audit my starting XI and squad depth. Where is the XI weakest, which positions lack a good backup, "
                 "and which squad players should start instead? Use the stars in each XI role and hidden attributes."},
    {"id": "youth", "label": "Youth development", "slices": ["squad"],
     "question": "Which young players (24 or under) have the biggest growth room, are they getting minutes, "
                 "and who should go on loan, stay, or be sold?"},
    {"id": "coaching", "label": "Coaching audit", "slices": ["staff"],
     "question": "Review my coaching staff: who is in the wrong job or area, which training areas are weak, "
                 "and what one hire or job change would help most?"},
    {"id": "roles", "label": "Who plays where", "slices": ["squad", "xi"],
     "question": "For each position in my XI, who is the best player and role by the estimated stars, "
                 "and is anyone playing out of position?"},
    {"id": "targets", "label": "Top 3 targets", "slices": ["shortlist", "xi", "squad"],
     "question": "From my scouting shortlist, pick the three best targets for the weakest positions in my XI. "
                 "For each: who they would replace, the role, why they fit, and any risk (hidden attributes, age, "
                 "contract, price). Name only players from the shortlist."},
    {"id": "contracts", "label": "Contract watch", "slices": ["squad"],
     "question": "Which important players have contracts ending within 18 months of the game date, "
                 "and who should I renew, sell or let go?"},
    {"id": "squad_plan", "label": "Squad plan", "slices": ["plan", "squad"],
     "question": "Using my squad plan for this season and the next two, give me numbered actions: who to promote "
                 "from the B team or U19, who to send on loan, who to sell or let go, whose contract to renew, and "
                 "which positions need a new backup. Name players from the plan, give the reason from its numbers, "
                 "and treat projected stars as estimates."},
    {"id": "office_offers", "label": "Offers and promises", "slices": ["office", "plan"],
     "question": "Go through the bids in my last save: for each bid for one of my players say sell, consider or keep, "
                 "with the reasons from his value, contract, age and place in my plan, and what counter-offer to ask "
                 "for. Then, for each of our bids on other clubs' players, say whether to hold, raise or walk away. "
                 "Then tell me which promises are at risk and what to do about them."},
    {"id": "foreign_players", "label": "Foreign players & affiliates", "slices": ["registration", "squad"],
     "question": "Check my squad's registration: how many non-EU slots I use, who will gain a local nationality soon, "
                 "which non-EU youngsters can't play for my B team, and how to use loans and affiliate clubs to develop "
                 "foreign youngsters and get round work-permit and non-EU limits. Say where FM27's rules may differ."},
]

AGENTS = [
    {"id": "tactics", "title": "Tactics Specialist",
     "brief": "Diagnose the starting XI: the two weakest positions, who is out of position, and the profile "
              "(position, role, key attributes) a replacement would need."},
    {"id": "scout", "title": "Chief Scout",
     "brief": "Given the tactics diagnosis, say which gaps the current squad can cover internally and which need a "
              "signing; describe the target profile."},
    {"id": "youth", "title": "Youth Development Analyst",
     "brief": "Given the tactics diagnosis, name the young players ready to step up, those who need a loan, and any "
              "prospect who could fill a gap instead of a signing."},
    {"id": "staff", "title": "Backroom Staff Evaluator",
     "brief": "Given the tactics diagnosis, judge the coaching staff: wrong jobs or areas, weak training areas, one change."},
    {"id": "manager", "title": "Manager Synthesis",
     "brief": "Read all four reports, resolve conflicts between them (for example a signing versus a ready youngster) "
              "and give five numbered actions for this week, most important first."},
]

COMPACT_BRIEF = (
    "Write a short club briefing in five sections with these headings: "
    + "; ".join(f"{a['title']} ({a['brief']})" for a in AGENTS)
    + ". Keep each section under 120 words."
)
