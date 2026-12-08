from fakeserver import CHANNELS, GUIDE, NOW, RECS, SERIES, MOVIE

from resources.lib.tunerbox import menus
from resources.lib.tunerbox.client import Client


def chans():
    c = Client("x")
    return [{"number": str(r[0]), "name": r[1], "logo": r[2], "group": r[3], "url": r[4], "alts": r[7]}
            for r in CHANNELS["channels"]] if c else []


def test_live_tv_is_favorites_then_the_lineup_then_the_extras():
    labels = [i["label"] for i in menus.live_groups(chans(), ["9"])]
    assert labels == ["Favorites (1)", "Local Lineup (2)", "More channels (2)"]
    assert [i["label"] for i in menus.live_groups(chans(), [], extras=False)] == ["Local Lineup (2)"]
    assert [i["label"] for i in menus.extra_groups(chans())] == ["Movies (1)", "News (1)"]
    assert [c["number"] for c in menus.pick_channels(chans(), "*fav", ["9"])] == ["9"]
    assert [c["number"] for c in menus.pick_channels(chans(), "News", extra=True)] == ["20002"]
    assert [c["number"] for c in menus.pick_channels(chans(), "Local Lineup")] == ["5", "9"]


def test_a_channel_shows_whats_on_and_can_be_starred_or_recorded():
    items = menus.channel_items(menus.pick_channels(chans(), "Local Lineup"), GUIDE, ["9"], NOW + 60)
    wxmi, espn = items
    assert wxmi["label"] == "5  WXMI  ·  Name That Tune" and wxmi["playable"] and not wxmi["folder"]
    assert wxmi["query"] == {"a": "play_live", "n": "5"}
    assert "S06E11 - Holiday Jams" in wxmi["info"]["plot"] and wxmi["art"]["thumb"] == "http://img/ntt.jpg"
    assert espn["label"].endswith("[LIVE]")
    assert wxmi["context"][0] == ("Add to Favorites", {"a": "fav", "n": "5", "on": "1"})
    assert espn["context"][0][0] == "Remove from Favorites"
    assert ("Record the series", {"a": "record", "n": "5", "start": str(NOW), "series": "1"}) in wxmi["context"]
    # nothing on: just the channel
    bare = menus.channel_items(menus.pick_channels(chans(), "News", extra=True), {}, [], NOW)[0]
    assert bare["label"] == "20002  Pluto News" and len(bare["context"]) == 1


def test_movies_play_and_shows_open():
    movie, show = menus.title_items([MOVIE, SERIES])
    assert movie["query"] == {"a": "play_vod", "id": "L3:m1"} and movie["playable"]
    assert movie["label"] == "11 Harrowhouse (1974)" and movie["info"]["year"] == 1974
    assert show["query"] == {"a": "vod_title", "id": "L2:s1"} and show["folder"]
    assert movie["context"] == [("Add to My List", {"a": "mylist", "id": "L3:m1", "on": "1"})]


def test_long_lists_page():
    q = {"a": "vod_list", "kind": "movie"}
    assert menus.next_page(q, 300, 0, 120) == {"next": {"a": "vod_list", "kind": "movie", "offset": "120"}}
    assert menus.next_page(q, 300, 240, 120) is None
    items = menus.title_items([MOVIE], menus.next_page(q, 300, 0, 120))
    assert items[-1]["label"] == "Next page"


def test_seasons_and_episodes_with_resume():
    seasons = menus.season_items(SERIES)
    assert [s["label"] for s in seasons] == ["Season 1  (1/2 watched)", "Season 2  (0/1 watched)"]
    eps = menus.episode_items(SERIES, "1")
    assert [e["label"] for e in eps] == ["1. Splinter", "2. Mentally Divergent"]
    assert eps[0]["info"]["playcount"] == 1 and eps[1]["resume"] == (600, 2700)
    one = dict(SERIES, seasons=[{"season": 2, "count": 1}])
    assert [e["label"] for e in menus.season_items(one)] == ["1. Year of the Monkey"]     # one season: its episodes


def test_recordings_play_and_upcoming_ones_are_listed():
    items = menus.recording_items(RECS)
    assert items[0]["label"] == "Chicago Fire: The Wrong Guy" and items[0]["query"] == {"a": "play_rec", "id": "4"}
    assert items[0]["resume"] == (1200, 2737) and "Commercials removed" in items[0]["info"]["plot"]
    assert items[0]["context"] == [("Delete recording", {"a": "rec_delete", "id": "4"})]
    assert items[1]["label"].startswith("Game Night") and not items[1]["playable"]
    assert len(items) == 2                                                     # the failed one isn't shown


def test_sports_on_now_play_their_channel():
    d = {"on_now": [{"title": "College Basketball", "subtitle": "Indiana at Iowa",
                     "ch": {"number": 223, "name": "FS1 HD", "logo": "l"}}]}
    g, = menus.sports_items(d)
    assert g["label"] == "Indiana at Iowa  ·  223 FS1 HD" and g["query"] == {"a": "play_live", "n": "223"}
