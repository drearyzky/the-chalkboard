from backroom import competition_names as cn


def test_parse_two_and_three_columns():
    assert cn.parse("11,Premier League\n67,La Liga,Spain\n") == ({11: "Premier League", 67: "La Liga"}, {"La Liga": "Spain"})


def test_names_csv_tolerates_excel_output():
    text = "\ufeffdatabase_id,name\r\n\r\n32,\"Serie A, Italy\"\r\nabc,Bad\r\n"
    assert cn.parse(text) == ({32: "Serie A, Italy"}, {})


def test_use_then_names_round_trip():
    cn.use({11: "Premier League"}, {"Premier League": "England"})
    assert cn.names() == {11: "Premier League"} and cn.nations() == {"Premier League": "England"}


def test_names_empty_by_default():
    assert cn.names() == {} and cn.nations() == {}
