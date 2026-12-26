// Preview-only fake of BackroomApi with fictional data. Not shipped.
(function () {
  const loadCaptions = ["Opening your save", "Loading all your players", "Loading your staff", "Loading matches", "Loading the board's plans", "Setting up the board"];
  let loadStep = 0;
  const P = (id, name, ts, ip, oop, ca, pa, age, extra = {}) => ({ id, name, age, team_slot: ts, positions: [ip || "MC"], accomplished: [], ca, pa,
    dev_gap: age < 24 && pa > ca ? pa - ca : null, consistency: 13, important_matches: 12, injury_proneness: 8, professionalism: 14, pressure: 12,
    floors: true, contract_end: "2029-06-30", apps: 0, minutes: 0, in_xi: !!ip && ts === 0, xi_ip: ts === 0 ? ip : null, xi_oop: ts === 0 ? oop : null, ...extra });
  const squad = [
    P(1, "Sam Keeper", 0, "GK", "GK", 136, 140, 31), P(2, "Leonardo Rightfordshire", 0, "DR", "DR", 105, 150, 19), P(3, "Ari Stone", 0, "DC", "DC", 151, 155, 29, { floors: false }),
    P(4, "Ben Wall", 0, "DC", "DC", 147, 160, 22), P(5, "Max Left", 0, "DL", "DL", 145, 165, 21), P(6, "Nico Ten", 0, "AMC", "MC", 165, 175, 22),
    P(7, "Dan Anchor", 0, "DM", "MC", 120, 160, 20), P(8, "Piran Pivot", 0, "DM", "DM", 140, 170, 19), P(9, "Kaiwingston Wingsworthy", 0, "AMR", "AMR", 150, 152, 24, { floors: null, consistency: null }),
    P(10, "Jay Flank", 0, "AML", "AML", 115, 158, 18), P(11, "Gus Nine", 0, "ST", "ST", 150, 150, 29), P(12, "Ollie Bench", 0, null, null, 138, 142, 27),
    P(13, "Bram Reserve", 1, null, null, 96, 150, 19), P(14, "Anselm Kid", 2, null, null, 70, 155, 16, { ca: null, dev_gap: null }),
  ];
  const adv = (b, bs, c, cs, need, req, w) => ({ best_area: b, best_stars: bs, current_area: c, current_stars: cs, needs_new_contract: need, required_job: req, willing: w });
  const staff = [
    { id: 1, name: "Rafa Gloves", job: "goalkeeping_coach", potential_job: "goalkeeping_coach", attrs: {}, advice: adv("Goalkeeping", 5, "Goalkeeping", 5, false, "goalkeeping_coach", null), preferred_jobs: [] },
    { id: 2, name: "Tom Twofold", job: "goalkeeping_coach", team_slot: 2, potential_job: "coach", attrs: {}, advice: adv("Possession_Tactical", 4, "Goalkeeping", 3.5, true, "coach", null), preferred_jobs: [] },
    { id: 3, name: "Hugo Shape", job: "coach", potential_job: "coach", attrs: {}, advice: adv("Defending_Tactical", 4, "Defending_Tactical", 4, false, "coach", null), preferred_jobs: ["coach"] },
    { id: 4, name: "Ivo Numbers", job: "performance_analyst", team_slot: 1, potential_job: "coach", attrs: {}, advice: adv("Attacking_Technical", 3.5, null, null, true, "coach", true), preferred_jobs: ["assistant_manager", "coach"] },
    { id: 5, name: "Erik Planner", job: "assistant_manager", potential_job: "assistant_manager", attrs: {}, advice: adv("Set_Pieces", 3, "Set_Pieces", 3, false, "coach", null), preferred_jobs: [] },
  ];
  const jobs = ["director_of_football", "technical_director", "manager", "assistant_manager", "coach", "fitness_coach", "goalkeeping_coach", "set_piece_coach",
    "head_of_youth_development", "scout", "chief_data_analyst", "recruitment_analyst", "performance_analyst", "head_performance_analyst", "loan_manager", "physio", "sports_scientist"];
  const q = new URLSearchParams(location.search);
  const first = q.get("wizard") === "1";
  const theme = q.get("club") === "1" ? { primary: "#7A1F3D", secondary: "#2E6DB4" } : null;
  squad.forEach((r) => { r.pkd_ip = r.xi_ip; r.pkd_oop = r.xi_oop; r.growth = r.pa - r.ca; r.young = r.age < 24; r.condition = 97; r.sharpness = 64; r.best_role = r.positions.includes("GK") ? { role: "Goalkeeper", position: "GK", stars: 3 } : { role: "Advanced Playmaker", position: r.positions[0] || "MC", stars: 3.5 }; });
  const groups = { Technical: { corners: 9, crossing: 11, dribbling: 15, finishing: 12, first_touch: 16, free_kick_taking: 10, heading: 7, long_shots: 13, long_throws: 4, marking: 6, passing: 17, penalty_taking: 11, tackling: 8, technique: 17 },
    Mental: { aggression: 9, anticipation: 15, bravery: 10, composure: 15, concentration: 13, decisions: 16, determination: 14, flair: 16, leadership: 8, off_the_ball: 14, positioning: 9, teamwork: 15, vision: 18, work_rate: 14 },
    Physical: { acceleration: 14, agility: 15, balance: 14, jumping_reach: 8, natural_fitness: 15, pace: 13, stamina: 15, strength: 9 },
    Goalkeeping: { aerial_reach: 2, command_of_area: 1, communication: 2, eccentricity: 3, handling: 2, kicking: 3, one_on_ones: 4, punching: 1, reflexes: 3, rushing_out: 3, throwing: 2 } };
  const pool = [
    ["Whiteley Ferreira", "Riverside Athletic", 25, ["DR", "WBR"], "Inside Full-Back", "DR", 3.5, 157, 163, 15, 14, 6, 16, 13, 42500000, 60000000, "2028-06-30", false],
    ["Jonas Wilde", "Harbour City", 23, ["DR"], "Full-Back", "DR", 3.5, 154, 170, 13, 12, 9, 14, 12, 31000000, null, "2029-06-30", false],
    ["Ivo Brandt", null, 27, ["DR", "DC"], "Wing-Back", "DR", 3, 150, 152, 12, 15, 4, 17, 15, 0, null, null, false],
    ["Marco Lenz", "Eastgate United", 22, ["WBR", "DR"], "Wing-Back", "DR", 3, 148, 168, 11, 9, 12, 10, 8, 18500000, 25000000, "2027-06-30", true],
  ].map(([name, club_name, age, positions, role, position, stars, ca, pa, consistency, important_matches, injury_proneness, professionalism, pressure, transfer_value, release_clause, contract_end, on_loan], i) =>
    ({ id: 900 + i, name, club_name, age, positions, role, position, stars, ca, pa, growth: pa - ca, consistency, important_matches, injury_proneness, professionalism, pressure, floors: true, transfer_value, release_clause, contract_end, wage: 50000, on_loan,
       league_minutes: [2410, 1880, 960, 1320][i], league_goals: [3, 1, 0, 2][i], league_xg: [1.9, 1.6, 0.4, 2.8][i],
       conversion: [14, 6, 0, 9][i] }));
  const FIRST = ["Whiteley", "Jonas", "Ivo", "Marco", "Teodor", "Callum", "Rafe", "Emil"], LAST = ["Ferreira", "Wilde", "Brandt", "Lenz", "Holloway", "Sorrel", "Quarry"];
  const poolName = (i) => `${FIRST[i % 8]} ${LAST[i % 7]}`;   // 8 x 7: no name repeats in the 48 rows
  window.pywebview = { api: {
    get_matches: async () => ({ ok: true, summary: { played: 6, won: 4, drawn: 1, lost: 1, goals_for: 14, goals_against: 5, team_rating: 7.08, shots: 83, xg: 11.35, xga: 5.6, xa: 8.4, mlg: 3 },
      matches: [["2026-09-27", "La Liga", true, "Harbour City", 3, 0, 7.42, 2.61, 64, 18, 8], ["2026-09-20", null, false, "Eastgate United", 1, 2, 6.71, 1.12, 55, 11, 3],
        ["2026-09-13", "La Liga", true, "Riverside Athletic", 2, 2, 6.95, 1.84, 58, 14, 5], ["2026-09-06", "La Liga", false, "North Vale", 2, 0, 7.18, 1.55, 49, 9, 4],
        ["2026-08-30", null, true, "Kingsport", 4, 1, 7.31, 3.02, 67, 21, 9], ["2026-08-23", "La Liga", false, "Old Town", 2, 0, 6.94, 1.21, 52, 10, 5]]
        .map(([date, competition, home, opponent, goals_for, goals_against, team_rating, xg_for, possession, shots, shots_on_target]) =>
          ({ date, competition, home, opponent, goals_for, goals_against, team_rating, xg_for, npxg_for: xg_for - 0.2, xg_against: Math.round((3.2 - xg_for) * 50) / 100 + 0.3, shots_against: 22 - shots, shots_on_target_against: Math.round((22 - shots) / 3), possession, shots, shots_on_target,
             passes_completed: 480 + shots * 4, passes_attempted: 560 + shots * 4, clear_cut_chances: Math.round(shots / 4), corners: 6, fouls: 11,
             yellow_cards: 2, red_cards: 0, distance_km: 111.8, progressive_passes: 44,
             us: { xg: xg_for, shots, shots_on_target, clear_cut_chances: Math.round(shots / 4), shots_outside_box: 5, woodwork: 1, possession,
               passes_completed: 480 + shots * 4, passes_attempted: 560 + shots * 4, progressive_passes: 44, final_third_passes: 96, crosses_completed: 6,
               tackles_completed: 15, headers_won: 12, fouls: 11, yellow_cards: 2, red_cards: 0, corners: 6, offsides: 2, distance_km: 111.8 },
             them: { xg: Math.round((3.2 - xg_for) * 50) / 100 + 0.3, shots: 22 - shots, shots_on_target: Math.round((22 - shots) / 3), clear_cut_chances: 1,
               shots_outside_box: 6, woodwork: 0, possession: 100 - possession, passes_completed: 360, passes_attempted: 450, progressive_passes: 31,
               final_third_passes: 58, crosses_completed: 4, tackles_completed: 19, headers_won: 14, fouls: 13, yellow_cards: 3, red_cards: 0, corners: 3, offsides: 1, distance_km: 114.2 },
             players: squad.slice(0, 14).map((r, i) => ({ player_id: r.id, name: r.name, position: r.positions[0], minutes: i < 11 ? 90 : 20,
               rating: i < 13 ? 6.4 + ((i * 7) % 15) / 10 : null, goals: i === 9 ? 2 : 0, assists: i === 7 ? 1 : 0, passes_completed: 40 + i, passes_attempted: 46 + i,
               came_on: i >= 11 ? 70 : null, went_off: null })) })) }),
    get_state: async () => ({ ok: true, first_run: first, prefs: { tours_seen: ["squad", "matches", "staff", "scouting", "nextmatch", "office", "backroom"], floors: { consistency: 12, important_matches: 12, professionalism: 12, pressure: 10, injury_proneness_max: 10 }, growth_age: 24, colours: theme }, os: "Windows", settings: { provider: "gemini", base_url: "", model: "gemini-model", last_save_path: "C:/saves/northbridge.fm" }, has_key: false, key_insecure: false, save: { path: "C:/saves/northbridge.fm", club_name: "Northbridge FC", game_date: "2026-07-18" } }),
    detect_saves: async () => ({ ok: true, dirs: ["C:\\Users\\you\\Documents\\Sports Interactive\\Football Manager 27\\games"], saves: [{ path: "a", name: "northbridge.fm", size: 1, modified: 1795240000 }, { path: "b", name: "backup.fm", size: 1, modified: 1795150000 }] }),
    get_squad: async () => ({ ok: true, club_name: "Northbridge FC", game_date: "2026-07-18", rows: squad, xi: squad.filter((r) => r.in_xi).map((r, i) => ({ slot: i, player_id: r.id, name: r.name, ip: r.xi_ip, oop: r.xi_oop, team_slot: r.team_slot, ip_role: "Box-to-Box Midfielder", ip_stars: [3.5, 3, 4, 2.5][i % 4], oop_role: "Central Midfielder", oop_stars: i === 3 ? null : [3, 3.5, 2.5][i % 3] })), xi_strength: { ip: 3.27, oop: 3.05, ip_known: 11, oop_known: 10, slots: 11 },
      boards: { "1": squad.filter((r) => r.in_xi).map((r, i) => ({ slot: i, player_id: i === 6 ? null : 900 + i, name: i === 6 ? null : ["Tom Reed", "Ivo Bauer", "Leo Cruz", "Sam Ortiz", "Jon Pike", "Ali Haddad", "", "Ben Moss", "Ray Kent", "Dan Faro", "Kim Lee"][i], ip: r.xi_ip, oop: r.xi_oop, ip_role: "Central Midfielder", ip_stars: [2.5, 3, 2, 2.5][i % 4], oop_role: "Central Midfielder", oop_stars: [2, 2.5, 3][i % 3] })), "2": [] },
      board_strength: { "1": { ip: 2.55, oop: 2.4, ip_known: 10, oop_known: 10, slots: 11 }, "2": { ip: null, oop: null, ip_known: 0, oop_known: 0, slots: 11 } },
      loaned_out: [{ id: 801, name: "Hugo Varga", club_name: "Fallowfield Athletic", loan_end: "2027-06-30", age: 20, positions: ["ST"], ca: 128, pa: 165, starts: 14, sub_apps: 5, league_minutes: 1312, average_rating: 7.04, league_goals: 6 },
                   { id: 802, name: "Bram Serra", club_name: "Leganés", loan_end: "2027-06-30", age: 19, positions: ["DC"], ca: 112, pa: 158, starts: 22, sub_apps: 1, league_minutes: 1980, average_rating: 6.88, league_goals: 1 }] }),
    search_staff: async (f) => ({ ok: true, total: 3, note: null, rows: [
      { id: 1, name: "Marta Lumb", club_name: null, free: 1, job: "coach", age: 44, wage: 0, contract_end: null, stars: { Goalkeeping: 1.5, Fitness: 3 }, best_area: "Possession_Technical", best_stars: 4.5 },
      { id: 2, name: "Owen Hale", club_name: "Riverside", free: 0, job: "assistant_manager", age: 51, wage: 18000, contract_end: "2028-06-30", stars: { Goalkeeping: 1, Fitness: 3.5 }, best_area: "Attacking_Tactical", best_stars: 4.5 },
      { id: 3, name: "Kenji Mori", club_name: "Harbour City", free: 0, job: "fitness_coach", age: 38, wage: 9000, contract_end: "2027-06-30", stars: { Goalkeeping: 0.5, Fitness: 4.5 }, best_area: "Fitness", best_stars: 4.5 }] }),
    get_pool_staff: async (id) => ({ ok: true, id, name: "Marta Lumb", job: "coach", age: 44, free: 1, club_name: null, contract_end: null,
      areas: [{ area: "Possession_Technical", stars: 4.5 }, { area: "Attacking_Technical", stars: 4 }, { area: "Fitness", stars: 3 }],
      groups: { Coaching: { attacking: 16, possession: 17, technical: 17 }, Mental: { determination: 15, motivating: 14 } } }),
    get_coach_grid: async () => {
      const A = ["Attacking_Tactical", "Attacking_Technical", "Defending_Tactical", "Defending_Technical", "Possession_Tactical", "Possession_Technical", "Set_Pieces", "Fitness", "Goalkeeping"];
      const mk = (id, name, job, alone, on, allowed) => ({ id, name, job, count: on.length, areas: Object.fromEntries(A.map((a) => [a, { assigned: on.includes(a), allowed: allowed ? allowed.includes(a) : true, alone: alone[a] ?? 2.5, stars: on.includes(a) ? Math.max(0.5, (alone[a] ?? 2.5) - (on.length - 1)) : null }])) });
      const coaches = [mk(10, "Ulric Farrow", "coach", { Defending_Tactical: 4, Possession_Tactical: 3.5 }, ["Defending_Tactical", "Possession_Tactical"]),
        mk(11, "Emlyn Holloway", "assistant_manager", { Attacking_Tactical: 4, Possession_Tactical: 3.5 }, ["Attacking_Tactical"]),
        mk(12, "Nevin Tetley", "set_piece_coach", { Set_Pieces: 4.5 }, ["Set_Pieces"]),
        mk(13, "Fergus Pendry", "fitness_coach", { Fitness: 4.5 }, ["Fitness"], ["Fitness"]),
        mk(14, "Nestor Eskdale", "goalkeeping_coach", { Goalkeeping: 4 }, ["Goalkeeping"], ["Goalkeeping"])];
      const areas = A.map((a) => { const on = coaches.filter((c) => c.areas[a].assigned); const best = on.sort((x, y) => y.areas[a].stars - x.areas[a].stars)[0];
        return { area: a, coaches: on.length, workload: on.length >= 3 ? "Light" : on.length === 2 ? "Average" : on.length === 1 && ["Set_Pieces", "Goalkeeping"].includes(a) ? "Average" : "Heavy", lead: best ? best.areas[a].stars : 0, lead_coach: best ? best.name : null }; });
      return { ok: true, career_known: true, pool_read: true, coaches, areas,
        best: { gain: 2.75, changes: [{ id: 11, name: "Emlyn Holloway", area: "Possession_Tactical", on: true }, { id: 10, name: "Ulric Farrow", area: "Possession_Tactical", on: false }, { id: 10, name: "Ulric Farrow", area: "Defending_Technical", on: true }] },
        hires: [{ area: "Attacking_Technical", lead: 0, candidates: [{ id: 501, name: "Bram Marwood", club_name: "Brøndby", age: 59, free: false, stars: 4 }, { id: 502, name: "Teodor Radley", club_name: null, age: 47, free: true, stars: 3.5 }] },
          { area: "Possession_Technical", lead: 0, candidates: [{ id: 503, name: "Emlyn Midgley", club_name: "Fallowfield Athletic", age: 61, free: false, stars: 4.5 }] }],
        tips: ["Nobody trains Attacking Technical: Emlyn Holloway would give about 2.5★ (he'd then cover 2 categories).",
        "Ulric Farrow covers 2 categories, which costs about 1★ in each (alone he'd be 4★ in Defending Tactical)."] };
    },
    set_coach_assignment: async () => ({ ok: true }),
    get_staff: async () => ({ ok: true, club_name: "Northbridge FC", game_date: "2026-07-18", rows: staff, jobs }),
    get_player: async (id) => { const r = squad.find((x) => x.id === id) || squad[0]; return { ok: true, ...r, wage: 50000, groups,
      condition: 81, sharpness: 66,
      season_growth: { since: "2026-07-06", ca: -2, attrs: { pace: -1, stamina: -2, decisions: 1, composure: 1 }, note: null },
      ageing: { stage: "declining", falling_key: [{ attr: "stamina", change: -2 }, { attr: "pace", change: -1 }], focus: "stamina",
        physical_age: true, mentor: true, role_switch: { role: "Target Forward", stars: 3.5 }, injury_prone: false },
      season: [{ kind: "league", team_slot: 0, starts: 18, sub_apps: 3, minutes: 1612, average_rating: 7.31, goals: 6, assists: 5, pom: 2,
                 per90: { goals: 0.33, expected_goals: 0.29, non_penalty_expected_goals: 0.27, shots_on_target: 1.1, assists: 0.28, expected_assists: 0.24, key_passes: 2.4, dribbles: 1.9, clear_cut_chances_created: 0.5 } },
               { kind: "continental", team_slot: 0, starts: 6, sub_apps: 0, minutes: 512, average_rating: 7.05, goals: 1, assists: 2, pom: 0, per90: {} },
               { kind: "overall", team_slot: 0, starts: 27, sub_apps: 4, minutes: 2380, average_rating: 7.22, goals: 8, assists: 7, pom: 2, per90: {} }],
      stats: { group: "ATT", minutes: 1612, league_name: "La Liga", pizza: "top5", note: null, rows: [{ key: "goals", label: "Goals", per90: 0.33, total: 6, is_rate: false, lower_better: false, league_rank: 4, league_n: 61, league_tie: false, top5_rank: 31, top5_n: 286, top5_tie: false, pct: 89 }, { key: "expected_goals", label: "xG", per90: 0.29, total: 5.2, is_rate: false, lower_better: false, league_rank: 7, league_n: 61, league_tie: false, top5_rank: 48, top5_n: 286, top5_tie: false, pct: 83 }, { key: "expected_assists", label: "xA", per90: 0.24, total: 4.3, is_rate: false, lower_better: false, league_rank: 9, league_n: 61, league_tie: false, top5_rank: 70, top5_n: 286, top5_tie: false, pct: 76 }, { key: "shots", label: "Shots", per90: 2.9, total: 52, is_rate: false, lower_better: false, league_rank: 12, league_n: 61, league_tie: false, top5_rank: 95, top5_n: 286, top5_tie: false, pct: 67 }, { key: "shots_on_target", label: "Shots on target", per90: 1.1, total: null, is_rate: false, lower_better: false, league_rank: 30, league_n: 61, league_tie: false, top5_rank: 160, top5_n: 286, top5_tie: false, pct: 44 }, { key: "key_passes", label: "Key passes", per90: 2.4, total: null, is_rate: false, lower_better: false, league_rank: 2, league_n: 61, league_tie: false, top5_rank: 11, top5_n: 286, top5_tie: false, pct: 96 }, { key: "clear_cut_chances_created", label: "Clear-cut chances created", per90: 0.5, total: null, is_rate: false, lower_better: false, league_rank: 40, league_n: 61, league_tie: false, top5_rank: 220, top5_n: 286, top5_tie: false, pct: 23 }, { key: "pass_pct", label: "Pass completion", per90: 82, total: null, is_rate: true, lower_better: false, league_rank: 22, league_n: 61, league_tie: false, top5_rank: 120, top5_n: 286, top5_tie: false, pct: 58 }, { key: "dribbles", label: "Dribbles", per90: 1.9, total: null, is_rate: false, lower_better: false, league_rank: 5, league_n: 61, league_tie: false, top5_rank: 28, top5_n: 286, top5_tie: false, pct: 90 }, { key: "possession_won", label: "Possession won", per90: 4.1, total: null, is_rate: false, lower_better: false, league_rank: 33, league_n: 61, league_tie: false, top5_rank: 170, top5_n: 286, top5_tie: false, pct: 41 }, { key: "possession_lost", label: "Possession lost", per90: 11.2, total: null, is_rate: false, lower_better: true, league_rank: 41, league_n: 61, league_tie: false, top5_rank: 200, top5_n: 286, top5_tie: false, pct: 30 }, { key: "mlg", label: "Mistakes leading to goal", per90: 0.06, total: 1, is_rate: false, lower_better: true, league_rank: 15, league_n: 61, league_tie: false, top5_rank: 90, top5_n: 286, top5_tie: false, pct: 69 }] },
      injuries: { current: [{ date: "2026-07-15", type: "hamstring strain" }],
                  history: [{ date: "2026-02-10", severity: "moderate", cause: "in_match" }, { date: "2025-10-03", severity: "slight", cause: "in_training" }, { date: "2025-04-22", severity: "major", cause: "in_match" }] },
      development: { target: { position: "AMC", role: "Advanced Playmaker", stars: 4, source: "xi" },
                     train: [{ attr: "off_the_ball", value: 11 }, { attr: "composure", value: 13 }, { attr: "teamwork", value: 14 }],
                     also: [{ attr: "flair", value: 12 }, { attr: "agility", value: 13 }], headroom: 9, near_ceiling: false, injury_prone: true },
      attributes: Object.assign({}, ...Object.values(groups)),
      roles: [
        { position: "AMC", phase: "in_possession", role: "Advanced Playmaker", stars: 4, key: ["first_touch", "passing", "technique", "composure", "decisions", "off_the_ball", "teamwork", "vision"], preferable: ["crossing", "dribbling", "anticipation", "flair", "acceleration", "agility"] },
        { position: "AMC", phase: "in_possession", role: "Free Role", stars: 4, key: ["dribbling", "first_touch", "long_shots", "passing", "technique", "composure", "flair", "off_the_ball", "vision"], preferable: ["crossing", "finishing", "anticipation", "decisions"] },
        { position: "AMC", phase: "in_possession", role: "Second Striker", stars: 3, key: ["finishing", "first_touch", "anticipation", "composure", "off_the_ball", "acceleration"], preferable: ["dribbling", "passing", "technique"] },
        { position: "MC", phase: "in_possession", role: "Midfield Playmaker", stars: 3.5, key: ["first_touch", "passing", "technique", "composure", "decisions", "off_the_ball", "teamwork", "vision"], preferable: ["dribbling", "flair"] },
        { position: "MC", phase: "in_possession", role: "Central Midfielder", stars: 3, key: ["first_touch", "passing", "tackling", "decisions", "teamwork"], preferable: ["technique", "vision"] },
        { position: "AMC", phase: "out_of_possession", role: "Attacking Midfielder", stars: 4, key: ["anticipation", "decisions", "work_rate"], preferable: ["teamwork", "stamina"] },
        { position: "AMC", phase: "out_of_possession", role: "Splitting Outlet Attacking Midfielder", stars: 2.5, key: ["anticipation", "concentration", "decisions", "off_the_ball", "teamwork", "pace"], preferable: ["composure"] },
        { position: "ST", phase: "in_possession", role: "False Nine", stars: null, key: ["dribbling", "passing", "vision"], preferable: [] }],
      hidden: { consistency: 13, dirtiness: 6, important_matches: 12, injury_proneness: 8, versatility: 12, adaptability: 15, ambition: 14, loyalty: 12, pressure: 12, professionalism: 14, sportsmanship: 12, temperament: 14, controversy: 8 },
      position_ratings: { GK: 1, DR: 1, DC: 1, DL: 1, WBR: 1, WBL: 1, DM: 9, MR: 16, MC: 18, ML: 10, AMR: 18, AMC: 20, AML: 12, ST: 12 }, best_positions: ["AMC", "MC", "AMR", "MR"] }; },
    get_pool: async () => ({ ok: true, count: 12282, built_for: "2027-05-23", roles: { DR: ["Full-Back", "Inside Full-Back", "Wing-Back"], WBR: ["Wing-Back", "Advanced Wing-Back"], ST: ["Centre Forward", "Channel Forward"] } }),
    search_pool: async (f, r, s, page) => ({ ok: true, total: 1501, page: page || 0, pages: 8, rows: Array.from({ length: 48 }, (_, i) => ({ ...pool[i % pool.length], id: 900 + i, name: poolName(i) })) }),
    name_player: async () => ({ ok: true }),
    get_plan: async () => {
      const M = (id, name, age, squad, stars, extra = {}) => ({ player_id: id, name, age, squad, ca: 140, stars, projected: false, basis: null, tags: [], stats: null, ...extra });
      const F = (p, stars, basis = "age curve", tags = []) => ({ ...p, stars, projected: true, basis, tags });
      const dc1 = M(11, "Paulo Centrebury", 27, 0, 4), dc2 = M(12, "Piran Stopperson", 24, 0, 3.5);
      const bk = M(13, "Iago Reserva", 29, 0, 2.5), kid = M(40, "Nevin Canterano", 18, 1, 2, { stats: { minutes: 1240, league_name: "Primera Federación", best: [{ label: "Interceptions", rank: 3, n: 61 }, { label: "Headers won", rank: 7, n: 61 }] } });
      const dl = M(21, "Hollis Lateral", 32, 0, 3.5, { tags: ["ageing", "declining: Pace −2, Acceleration −1", "contract ends 2027-06-30"] });
      const dlb = M(22, "Soren Banda", 22, 0, 3);
      return { ok: true, state: "ok", pool_read: true, seasons: ["2026/27", "2027/28", "2028/29"], rows: [
        { position: "DC", role: "Central Defender", cells: [
          { starters: [dc1, dc2], left: [], backup: bk, backup_gap: 1, gap: true, next: kid, ready: null },
          { starters: [F(dc1, 4), F(dc2, 4, "own growth")], left: [], backup: F(bk, 2.5), backup_gap: 1.5, gap: true, next: F(kid, 3), ready: null },
          { starters: [F(dc1, 4), F(dc2, 4, "own growth")], left: [], backup: F(kid, 3.5), backup_gap: 0.5, gap: false, next: null, ready: 40 }] },
        { position: "DL", role: "Full-Back", cells: [
          { starters: [dl], left: [], backup: dlb, backup_gap: 0.5, gap: false, next: null, ready: null },
          { starters: [], left: ["Hollis Lateral"], backup: F(dlb, 3.5, "own growth"), backup_gap: 0, gap: false, next: null, ready: null },
          { starters: [], left: ["Hollis Lateral"], backup: F(dlb, 3.5, "own growth"), backup_gap: 0, gap: false, next: null, ready: null }] },
      ] };
    },
    get_next_match: async () => {
      const XI = (names) => names.map(([name, position], i) => ({ player_id: 700 + i, name, position, side: position.endsWith("L") ? "L" : position.endsWith("R") ? "R" : "C" }));
      const R = (id, name, condition, sharpness, fatigue, load, status = "starts", minutes = null, instead = null) =>
        ({ player_id: id, name, condition, sharpness, fatigue, load, status, minutes, replacement: instead && { player_id: 990 + id, name: instead } });
      return { ok: true, read_at: "2026-10-01 20:15", ideas: { created_at: "2026-10-01", text: "**Stop their wide play**\n- Cross Engagement: Stop Crosses. They cross far more than most of their league.\n- Leonardo Rightfordshire's replacement: Mark Tighter on Casper Winghold.\n\n**Attack their left side**\n- Kaiwingston Wingsworthy: he is quicker than Edwin Slowe." },
        matches: [
          { date: "2026-10-03", opponent: "Harbour City", home: true, competition: "League", priority: 1, full: true, missing: [],
            their_xi: { based_on: 7, guess_from_ability: false, shape: "3 FWD", xi: XI([["Milo Glovesby", "GK"], ["Otto Rightman", "DR"], ["Viktor Slabb", "DC"], ["Tobin Marsh", "DC"], ["Edwin Slowe", "DL"], ["Hal Midwinter", "DM"], ["Joss Carver", "MC"], ["Remy Oakes", "MC"], ["Casper Winghold", "AML"], ["Lars Dribbley", "AMR"], ["Bruno Target", "ST"]]) },
            out: [{ player_id: 720, name: "Felix Crutchley" }],
            style: [{ stat: "possession_percent", theirs: 47.2, league: 50, word: null }, { stat: "crosses_attempted", theirs: 24.6, league: 16.8, word: "crosses a lot" }, { stat: "shots_outside_box", theirs: 6.9, league: 4.7, word: "shoots from distance" },
              { stat: "progressive_passes", theirs: 38.1, league: 41.5, word: null }, { stat: "final_third_passes", theirs: 58.4, league: 63.2, word: null }, { stat: "offsides", theirs: 0.9, league: 1.8, word: "rarely runs in behind" }],
            danger: [{ player_id: 708, name: "Casper Winghold", position: "AML", side: "L", from_attributes: false }, { player_id: 710, name: "Bruno Target", position: "ST", side: "C", from_attributes: false }, { player_id: 706, name: "Joss Carver", position: "MC", side: "C", from_attributes: false }],
            gaps: [{ their: "Edwin Slowe", our: "Kaiwingston Wingsworthy", attr: "pace", gap: 6 }, { their: "Viktor Slabb", our: "Gus Nine", attr: "acceleration", gap: 5 }, { their: "Otto Rightman", our: "Jay Flank", attr: "pace", gap: 4 }],
            defending: { mistakes: 4, pressures_per_90: 14.2, players: [{ player_id: 702, name: "Viktor Slabb", yellow_cards: 4, mistakes: 2, fouls_per_90: 2.1 }, { player_id: 705, name: "Hal Midwinter", yellow_cards: 3, mistakes: 1, fouls_per_90: 1.8 }, { player_id: 704, name: "Edwin Slowe", yellow_cards: 2, mistakes: 1, fouls_per_90: 1.2 }] },
            ours: { priority: 1, players: [R(1, "Sam Keeper", 98, 92, 80, 90), R(2, "Leonardo Rightfordshire", 84, 88, 350, 180, "rest", null, "Will Coverdale"), R(3, "Ari Stone", 97, 91, 210, 90), R(4, "Ben Wall", 96, 90, 190, 90), R(5, "Max Left", 95, 89, 240, 90),
              R(8, "Piran Pivot", 96, 93, 260, 90), R(7, "Dan Anchor", 97, 87, 150, 90), R(6, "Nico Ten", 94, 95, 380, 270, "rest", 0, "Ollie Bench"), R(9, "Kaiwingston Wingsworthy", 95, 94, 330, 180, "starts", 75), R(10, "Jay Flank", 94, 92, 360, 195, "starts", 60), R(11, "Gus Nine", 93, 90, 455, 180, "rest", null, "Bram Reserve")] } },
          { date: "2026-10-07", opponent: "Eastgate United", home: false, competition: "Cup", priority: 0, full: false, missing: [],
            their_xi: { based_on: 7, guess_from_ability: false, shape: "2 FWD", xi: XI([["Pelle Handley", "GK"], ["Rory Flankwell", "DR"], ["Sven Boulder", "DC"], ["Amos Pillar", "DC"], ["Theo Overlap", "DL"], ["Gil Shields", "DM"], ["Marek Tempo", "MC"], ["Dario Vision", "AMC"], ["Ludo Byline", "ML"], ["Fynn Poacher", "ST"], ["Abel Tower", "ST"]]) },
            out: [], style: [{ stat: "possession_percent", theirs: 58.3, league: 50, word: "keeps the ball" }, { stat: "crosses_attempted", theirs: 12.1, league: 16.8, word: "rarely crosses" }],
            danger: [{ player_id: 709, name: "Fynn Poacher", position: "ST", side: "C", from_attributes: false }],
            ours: { priority: 0, players: [R(1, "Sam Keeper", 98, 92, 80, 180), R(2, "Leonardo Rightfordshire", 84, 88, 350, 180), R(3, "Ari Stone", 97, 91, 210, 180), R(4, "Ben Wall", 96, 90, 190, 180), R(5, "Max Left", 95, 89, 240, 180),
              R(8, "Piran Pivot", 96, 93, 260, 180), R(7, "Dan Anchor", 97, 87, 150, 180), R(6, "Nico Ten", 94, 95, 380, 270, "bench_late", null, "Ollie Bench"), R(9, "Kaiwingston Wingsworthy", 95, 94, 330, 255), R(10, "Jay Flank", 94, 92, 360, 255), R(11, "Gus Nine", 93, 90, 455, 180)] } },
        ] };
    },
    get_office: async () => ({ ok: true, due: 2, bids_for_us: 2, our_bids: 1,
      promises: [
        { player_id: 11, name: "Paulo Centrebury", squad: 0, kind: "playing_time", kind_label: "Playing time", made_on: "2026-08-01", deadline: "2026-12-20", days_left: 21, urgency: "soon", minutes_share: 34 },
        { player_id: 12, name: "Piran Stopperson", squad: 0, kind: "preferred_position_and_role", kind_label: "Preferred position and role", made_on: null, deadline: "2026-11-01", days_left: -28, urgency: "overdue", in_xi: false },
        { player_id: 40, name: "Nevin Canterano", squad: 1, kind: "playing_time", kind_label: "Playing time", made_on: null, deadline: "2027-06-01", days_left: 184, urgency: "ok", minutes_share: 12 }],
      board: [
        { kind_label: "Improve training facilities", status_label: "In progress", requested_on: null, started_on: "2026-09-01", expected_completion_on: "2027-08-01" },
        { kind_label: "More coaches allowed", status_label: "Waiting for the board", requested_on: "2026-11-20", started_on: null, expected_completion_on: null }] }),
    get_targets: async () => {
      const T = (id, name, club, age, verdict, fit, better, trust, risks) => ({ player_id: id, name, club_name: club, age, report: { verdict, fit, better, trust, deal: risks.filter((x) => x.includes("fee")).join(""), risks: risks.filter((x) => !x.includes("fee")) } });
      return { ok: true, state: "ok", any_weak: true, budget: { month: "2027-04-01", transfer_budget: 91332790, wage_room: 676999 },
        spots: [
          { slot: 3, player_id: 4, name: "Leonardo Rightfordshire", position: "DR", role: "Full-Back", stars: 2, ca: 138,
            reasons: ["2.0★ in his role, XI average 3.1★", "CA 138, XI average 152", "low in Tackles won, Possession won"],
            ideal: [T(501, "Casimir Whitlock", "Liverpool", 26, "Clear upgrade", "3.5★ vs 2.0★ as Full-Back, CA 164 vs 138", ["Pace 19 vs 13", "Dribbles 2.41 vs 0.86", "Crossing 15 vs 11"], "2,744 league minutes in Premier League, level 1 of 31", ["€95M fee, €210K/week, over your budget"]),
                    T(502, "Vesno Pickering", "Aston Villa", 25, "Upgrade", "3.0★ vs 2.0★ as Full-Back, CA 152 vs 138", ["Tackles won 2.10 vs 1.20", "Acceleration 16 vs 13"], "2,310 league minutes in Premier League, level 1 of 31", ["€48M fee, €120K/week, fits your budget"])],
            realistic: [T(502, "Vesno Pickering", "Aston Villa", 25, "Upgrade", "3.0★ vs 2.0★ as Full-Back, CA 152 vs 138", ["Tackles won 2.10 vs 1.20", "Acceleration 16 vs 13"], "2,310 league minutes in Premier League, level 1 of 31", ["€48M fee, €120K/week, fits your budget"]),
                        T(503, "Fergus Brackley", "Club Brugge", 22, "Gamble", "2.5★ vs 2.0★ as Full-Back, CA 145 vs 138", ["Stamina 16 vs 12"], "1,980 league minutes in Belgian Pro League, level unknown (few players loaded from this league)", ["Injury proneness 13 (your floor 10)", "€18M fee, €40K/week, fits your budget"])] },
        ] };
    },
    import_player_names: async () => ({ ok: true, named: 19, missing: [] }),
    get_pool_player: async (id) => { const r = squad[0]; return { ok: true, ...r, name: "Unnamed player (FM ID 2002087752)", named_by_you: false, club_name: "Riverside Athletic", transfer_value: 42500000, release_clause: 60000000, wage: 90000, groups,
      hidden: { consistency: 14, dirtiness: 6, important_matches: 13, injury_proneness: 8, versatility: 11, professionalism: 15, pressure: 12 },
      roles: r.roles || [], attributes: r.attributes || {}, position_ratings: r.position_ratings || {}, best_positions: [] }; },
    start_pool: async () => ({ ok: true, job_id: "p1" }),
    pool_status: async () => ({ ok: true, state: "done", result: 12282 }),
    get_backroom: async () => ({ ok: true, loaded: true, busy: false, slices: ["squad", "staff", "xi", "briefing"],
      chips: [["squad_audit", "Squad & XI audit"], ["youth", "Youth development"], ["coaching", "Coaching audit"], ["roles", "Who plays where"], ["contracts", "Contract watch"]]
        .map(([id, label]) => ({ id, label, question: label + "?", slices: ["squad"] })),
      reports: [{ id: 2, created_at: "2026-11-22T10:00:00", mode: "full", game_date: "2026-07-18" }, { id: 1, created_at: "2026-11-21T10:00:00", mode: "compact", game_date: "2026-07-12" }],
      messages: [{ role: "user", content: "Who should start in midfield?" },
        { role: "assistant", content: "**Start Cole Vance and Ari Pass.**\n- Vance is your best Deep-Lying Playmaker (about 4 stars).\n- Pass covers the Box-to-Box role; his stamina is 16.\n\nKeep Leo Right as cover: consistency is unknown, so check him in training first.\n\n**Young talent with the biggest growth room**\n| Player | Age | Growth | Minutes | Recommendation |\n|---|---|---|---|---|\n| **Kai Wing** (B) | 18 | 45 | 3752 | Keep: regular senior minutes already. |\n| **Tom Reed** (First) | 19 | 44 | 526 | Loan: high ceiling but hardly used. |\n| **Eli Stone** (U19) | 16 | 40 | 54 | Loan to a youth-focused club. |" }] }),
    send_chat: async () => ({ ok: true, job_id: "j1" }), ai_status: async () => ({ ok: true, state: "done", result: "OK" }),
    start_briefing: async () => ({ ok: true, job_id: "j2" }), clear_chat: async () => ({ ok: true }),
    copy_prompt: async () => ({ ok: true, text: "prompt" }),
    get_report: async () => ({ ok: true, report: { id: 1, mode: "full", game_date: "2026-07-18", created_at: "2026-11-22T10:00:00",
      sections: [{ title: "Tactics Specialist", text: "Weakest: **left back** and the second striker.\n- Max Left: competent only" }, { title: "Manager Synthesis", text: "1. Play Vance at DM\n2. Loan Kai Wing" }] } }),
    get_staff_member: async (id) => { const r = staff.find((x) => x.id === id) || staff[0]; return { ok: true, ...r, jobs,
      groups: { Coaching: { attacking: 14, defending: 9, fitness: 6, goalkeeping: 17, possession: 15, set_pieces: 8, tactical: 13, technical: 12, working_with_youngsters: 15 }, Mental: { adaptability: 12, authority: 15, determination: 14, motivating: 13, people_management: 12 }, Knowledge: { judging_player_ability: 13, judging_player_potential: 14, judging_staff_ability: 10, negotiating: 9, tactical_knowledge: 12, analysing_data: 11 }, Medical: { physiotherapy: 2, sports_science: 4 } },
      areas: [["Possession_Tactical", 4], ["Goalkeeping", 3.5], ["Attacking_Tactical", 3.5], ["Possession_Technical", 3.5], ["Attacking_Technical", 3], ["Defending_Tactical", 3], ["Set_Pieces", 2.5], ["Defending_Technical", 2.5], ["Fitness", 2]].map(([area, stars]) => ({ area, stars })) }; },
    save_preferences: async () => ({ ok: true }), set_club_colours: async () => ({ ok: true }),
    set_preferred_jobs: async () => ({ ok: true }), save_ai_settings: async () => ({ ok: true }), test_ai: async () => ({ ok: true, message: "Connected: the model replied." }),
    finish_wizard: async () => ({ ok: true }), mark_tour_seen: async () => ({ ok: true }), reset_tours: async () => ({ ok: true }), pick_save_file: async () => ({ ok: true, path: "C:/saves/Northbridge.fm" }), start_load: async () => { loadStep = 0; return { ok: true, job_id: "j" }; },
    load_status: async () => { const i = loadStep++; return i < 3 * loadCaptions.length
      ? { ok: true, state: "running", percent: Math.floor(i / 3 / loadCaptions.length * 100), message: loadCaptions[Math.floor(i / 3)] }
      : { ok: true, state: "done", percent: 100, message: "Loaded", club_name: "Northbridge FC" }; },
  } };
})();
