"""script.tunerbox.tv's screens as data: Home's rows, the guide's grid and moves, channel up/down, number entry,
the banner, and the remote's buttons."""
import time

from tbtv import keys, model

NOW = 1797184800          # a half hour


def prog(start, mins, title="Show", **kw):
    return dict({"start": start, "stop": start + mins * 60, "title": title}, **kw)


CHANS = [{"number": n, "name": f"CH{n}", "logo": ""} for n in ("2", "5", "6", "9", "20001")]


# ------------------------------------------------------------------ Home
def test_home_rows_follow_the_servers_order_and_leave_out_empty_ones():
    d = {"rows": ["sports", "cont", "fav"],
         "sports": [prog(NOW, 120, "NFL Football", matchup="Titans at Lions", is_live=1,
                         ch={"number": 5, "name": "WXMI"}, image="g.jpg")],
         "continue": [{"type": "vod", "id": "m1", "kind": "movie", "name": "Aliens", "year": "1986", "pct": 40,
                       "poster": "p.jpg"},
                      {"type": "rec", "id": 7, "title": "News", "start": NOW}],
         "favorites": []}
    rows = model.home_rows(d)
    assert [r[0] for r in rows] == ["sports", "cont"]
    game = rows[0][2][0]
    assert game["label"] == "NFL Football: Titans at Lions" and game["key"] == "5" and game["badge"] == "LIVE"
    assert game["kind"] == "chan" and game["shape"] == "wide" and game["art"] == "g.jpg"
    movie = rows[1][2]
    assert len(movie) == 1 and movie[0]["shape"] == "poster" and movie[0]["meta"] == "Movie · 1986 · 40% watched"


def test_home_continue_watching_opens_the_episode_to_resume():
    d = {"rows": ["cont"], "continue": [{"type": "vod", "id": "s1", "resume": "s1:e5", "kind": "series", "name": "X"}]}
    assert model.home_rows(d)[0][2][0]["key"] == "s1:e5"


# ------------------------------------------------------------------ live TV
def test_channel_up_and_down_go_through_the_lineup_and_wrap():
    line = model.lineup(CHANS)
    assert [c["number"] for c in line] == ["2", "5", "6", "9"]          # 20000+ only when the setting says so
    assert model.step(line, "5", 1)["number"] == "6"
    assert model.step(line, "9", 1)["number"] == "2"
    assert model.step(line, "2", -1)["number"] == "9"
    assert model.step(line, "20001", 1)["number"] == "2"                 # from an extra channel: wraps to the start
    assert model.step(line, "7", 1)["number"] == "9" and model.step(line, "7", -1)["number"] == "6"


def test_a_typed_number_tunes_that_channel_or_the_next_one_up():
    assert model.nearest(CHANS, "6")["number"] == "6"
    assert model.nearest(CHANS, "7")["number"] == "9"
    assert model.nearest(CHANS, "99999") is None


def test_number_entry_waits_for_a_pause_unless_the_number_is_full():
    e = model.NumberEntry(longest=3)
    assert e.press(1, 100.0) is False and not e.due(101.0) and e.due(102.5)
    assert e.press(2, 102.6) is False and e.press(3, 102.7) is True and e.take() == "123" and e.digits == ""


def test_the_banner_shows_the_show_on_now_and_the_next():
    ch = {"number": "5", "name": "WXMI", "logo": "l.png"}
    d = {"now": prog(NOW, 60, "NFL Football", subtitle="Titans at Lions", is_live=1, is_new=1, descr="Game"),
         "next": prog(NOW + 3600, 30, "News")}
    b = model.banner(ch, d, NOW + 900)
    assert b["title"] == "NFL Football" and b["subtitle"] == "Titans at Lions" and b["badges"] == ["LIVE", "NEW"]
    assert b["pct"] == 25 and b["next"].startswith("Next: ") and b["next"].endswith(" News")
    assert model.banner(ch, {}, NOW)["title"] == "WXMI"         # no guide: the channel's name


# ------------------------------------------------------------------ the guide
def test_guide_cells_are_clipped_to_the_two_hours_shown():
    listings = [prog(NOW - 1800, 60, "A"), prog(NOW + 1800, 30, "B"), prog(NOW + 7200, 30, "Later")]
    cells = model.cells(listings, NOW, 376, 1496)
    assert [(c[0]["title"], c[1], c[2], c[3], c[4]) for c in cells] == [
        ("A", 376, 374, True, False), ("B", 376 + 374, 374, False, False)]


def test_moving_right_and_left_goes_show_by_show_and_scrolls_by_half_hours():
    start = model.guide_start(time.time())
    listings = [prog(start, 30, "A"), prog(start + 1800, 120, "B"), prog(start + 9000, 30, "C")]
    t0, at = model.guide_move(listings, start, start + 60, 1)
    assert (t0, model.pick_cell(listings, t0, at)["title"]) == (start, "B")     # A -> B, still on screen
    t0, at = model.guide_move(listings, t0, at, 1)
    assert t0 == start + 1800                     # B runs past the right edge: a half hour on, still on B
    t0, at = model.guide_move(listings, t0, at, 1)
    assert (t0, model.pick_cell(listings, t0, at)["title"]) == (start + 3600, "C")
    t0, at = model.guide_move(listings, t0, at, -1)
    assert (t0, model.pick_cell(listings, t0, at)["title"]) == (start + 3600, "B")
    t0, at = model.guide_move(listings, t0, at, -1)
    assert (t0, model.pick_cell(listings, t0, at)["title"]) == (start + 1800, "B")   # back to B's start
    t0, at = model.guide_move(listings, t0, at, -1)
    assert (t0, model.pick_cell(listings, t0, at)["title"]) == (start, "A")          # and on to A


def test_the_guide_never_scrolls_before_the_half_hour_on_now():
    start = model.guide_start(time.time())
    listings = [prog(start, 30, "Now")]
    assert model.guide_move(listings, start, start + 60, -1)[0] == start


def test_guide_filters_favorites_and_genres():
    assert [c["number"] for c in model.guide_filter(CHANS, "fav", [5, "9"], {})] == ["5", "9"]
    assert [c["number"] for c in model.guide_filter(CHANS, "sports", [], {"5": "sports", "6": "news"})] == ["5"]
    assert model.guide_filter(CHANS, "", [], {}) == CHANS


# ------------------------------------------------------------------ panels
def test_sports_rows_show_live_only_once_a_game_has_started():
    now = time.time()
    rows = model.sports_rows([prog(now - 600, 120, "On", is_live=1, ch={"number": 9, "label": "ESPN"}),
                              prog(now + 600, 120, "Later", is_live=1, ch={"number": 9, "label": "ESPN"})], now)
    assert rows[0]["badge"] == "LIVE" and rows[0]["right"].startswith("9 ESPN · until ")
    assert rows[1]["badge"] == "" and rows[1]["number"] == "9"


def test_the_menu_offers_the_channel_on_only_while_watching():
    plain = [k for _, k, _ in model.menu()]
    assert "fav" not in plain and plain[-1] == "exit"
    watching = model.menu({"number": "5", "name": "WXMI"}, fav=True, playing=True)
    assert ("This channel", "fav", "★ Remove 5 WXMI from Favorites") in watching
    assert [k for _, k, _ in watching][-2:] == ["stop", "exit"]


def test_on_demand_header_lines():
    m = model.vod_meta({"kind": "movie", "year": "2020", "duration": "5915", "rating": "7.2", "genre": "Horror",
                        "av": {"h": 1080, "vcodec": "h264"}, "source_name": "Local Movies", "actors": "A, B",
                        "director": "C"})
    assert m["meta"] == "2020 · 1h 38m · ★ 7.2 · Horror"
    assert m["tech"] == "Movie · 1080p H264 · from Local Movies" and m["cast"] == "A, B · Directed by C"


# ------------------------------------------------------------------ the remote
class Action:
    def __init__(self, aid, code=0):
        self.aid, self.code = aid, code

    def getId(self):
        return self.aid

    def getButtonCode(self):
        return self.code


def test_kodi_actions_become_tunerbox_buttons():
    assert keys.name(Action(keys.REMOTE_0 + 7)) == "digit:7" and keys.digit("digit:7") == 7
    assert keys.name(Action(keys.CHANNEL_UP)) == "ch+" and keys.name(Action(keys.PAGE_DOWN)) == "pgdn"
    assert keys.name(Action(keys.CONTEXT_MENU, 0xF043)) == "menu"      # C: Kodi's context menu
    assert keys.name(Action(keys.NAV_BACK)) == "back" and keys.name(Action(keys.SELECT)) == "ok"


def test_letters_kodi_leaves_free_are_tunerboxs_shortcuts():
    # button codes as Kodi 21 sends them for a keyboard (checked with Input.ButtonEvent)
    assert keys.name(Action(0, 0xF047)) == "guide"        # G
    assert keys.name(Action(0, 0xF04F)) == "ondemand"     # O
    assert keys.name(Action(0, 0xF056)) == "favview"      # V
    assert keys.name(Action(0, 0xF041)) == "fav"          # A
    assert keys.name(Action(0, 0xF02F)) == "search"       # /
    assert keys.name(Action(0, 0xF02A)) == "fav"          # *
    assert keys.name(Action(0, 0xF05A)) == ""             # Z: nothing
    assert keys.name(Action(105, 0)) == ""                # the mouse


# ------------------------------------------------------------------ live TV going wrong
def test_a_dropped_feed_is_reconnected_three_times_then_its_backups_are_tried():
    assert model.recover("dropped", 0, 2, 0) == ("retry", 0)
    assert model.recover("dropped", 0, 2, 2) == ("retry", 0)
    assert model.recover("dropped", 0, 2, 3) == ("alt", 1)
    assert model.recover("dropped", 2, 2, 3) == ("nosignal", 2)


def test_a_feed_that_never_starts_gets_one_more_try_then_the_next_backup():
    assert model.recover("failed", 0, 1, 0) == ("retry", 0)
    assert model.recover("failed", 0, 1, 1) == ("alt", 1)
    assert model.recover("failed", 1, 1, 1) == ("nosignal", 1)
    assert model.recover("failed", 0, 0, 1) == ("nosignal", 0)


def test_busy_says_what_is_using_the_connections():
    full = [{"source": "Xtream", "limit": 1, "using": [
        {"title": "5 WXMI", "viewers": [{"name": "Den", "kind": "tv"}]},
        {"title": "News", "viewers": [{"name": "DVR", "kind": "dvr"}]}]}]
    assert model.busy_text(full) == ("All connections in use",
                                     "Xtream allows 1 connection at a time: 5 WXMI, recording News.")
    assert model.busy_text([]) is None


def test_the_feeds_panel_marks_the_one_watching_and_dead_ones():
    rows = model.feed_rows([{"alt": 0, "name": "WXMI", "source": "Cable", "status": ""},
                            {"alt": 1, "name": "", "source": "IPTV", "status": "dead"}], watching=0)
    assert rows[0] == {"label": "WXMI", "badge": "MAIN", "right": "Cable · Watching", "alt": 0}
    assert rows[1] == {"label": "Feed 2", "badge": "BACKUP 1", "right": "IPTV · Failed last scan", "alt": 1}


def test_the_main_menu_offers_switching_feed_only_when_the_channel_has_backups():
    assert "feeds" not in [k for _, k, _ in model.menu({"number": "5", "name": "X", "alts": 0}, playing=True)]
    assert ("This channel", "feeds", "Switch feed (2 backups)") in model.menu({"number": "5", "name": "X", "alts": 2})


def test_guide_cells_mark_recordings_and_series():
    p = prog(NOW, 60)
    assert model.rec_mark(p, NOW - 60) == ""
    assert model.rec_mark(dict(p, rec="scheduled"), NOW - 60) == "●"
    assert model.rec_mark(dict(p, rec="scheduled"), NOW + 60) == "● REC"
    assert model.rec_mark(dict(p, rec="recording"), NOW - 5) == "● REC"      # started a little early
    assert model.rec_mark(dict(p, series=True), NOW - 60) == "●●"


# ------------------------------------------------------------------ On Demand
def test_holding_left_or_right_skips_further_the_longer_it_is_held():
    r = model.SkipRun()
    assert r.step(30, 100.0) == 30
    assert r.step(30, 100.05) == 0                 # a key repeat too soon after
    steps = [r.step(30, 100.0 + 0.5 * i) for i in range(1, 18)]      # held: a repeat every 0.5 s
    assert steps[:2] == [30, 30] and steps[2:7] == [60] * 5 and steps[7:15] == [180] * 8 and steps[15:] == [600] * 2
    assert r.step(-10, 108.6) == -10               # the other way: starts afresh
    assert r.step(-10, 109.3) == -10 and r.step(-10, 110.0) == -10   # 0.6 s+ gaps: separate presses


def test_a_skip_lands_between_the_start_and_ten_seconds_before_the_end():
    assert model.skip_target(5, -10, 600) == 0
    assert model.skip_target(580, 30, 600) == 590
    assert model.skip_target(100, 30, 0) == 130


def test_subtitles_are_shifted_to_a_stream_that_starts_part_way_in():
    cues = [[1.0, 2.5, "Gone"], [61.0, 62.5, "Hello"], [3725.25, 3727.0, "<i>Later</i>\nTwo lines"]]
    assert model.srt(cues, 60) == ("1\n00:00:01,000 --> 00:00:02,500\nHello\n\n"
                                   "2\n01:01:05,250 --> 01:01:07,000\n<i>Later</i>\nTwo lines\n")
