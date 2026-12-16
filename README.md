# TunerBox for Kodi

A Kodi add-on for [TunerBox](https://github.com/pasiegel/tunerbox). It connects to your TunerBox server (the PC app or Docker) and plays what it has, the way the Roku app does:

* **Live TV:** your channels with their numbers and what's on now, grouped like the TunerBox guide, with Favorites first. Right-click a channel to star it or record what's on.
* **Kodi's TV guide:** one click sets up Kodi's own TV section with your TunerBox channels, numbers, logos and guide (through PVR IPTV Simple Client, which it installs if you don't have it).
* **On Demand:** Continue Watching, My List, movies and TV shows by category, and search. Where you stop is saved on TunerBox, so you can carry on from another screen.
* **Recordings:** your finished recordings, with resume, and delete from the right-click menu. Scheduled and in-progress recordings are listed too.
* **Sports:** games on now; select one to watch its channel.

It needs Kodi 20 (Nexus) or later. It has been tried on Kodi 21 on Windows so far; it's plain Python with nothing to compile, so other systems Kodi runs on (Fire TV, Android TV, Linux, LibreELEC, macOS) should work the same.

## Install

1. Download `plugin.video.tunerbox-<version>.zip` from the [Releases page](https://github.com/pasiegel/tunerbox-kodi/releases).
2. In Kodi, the first time: **Settings › System › Add-ons**, turn on **Unknown sources**.
3. **Add-ons › Install from zip file**, and pick the zip.

Kodi doesn't update the add-on by itself yet: to update, install the newer zip the same way. Your settings are kept.

## Setup

1. Open **Add-ons › TunerBox**. The first time, it asks for your TunerBox address: the one on TunerBox's Setup page, such as `192.168.1.20:8642`. If you leave out the port, 8642 is used.
2. Optional: choose **Set up Kodi's TV guide** to get your channels in Kodi's **TV** section. Give it a minute to load the guide.
3. In the add-on's settings, **This device's name** is how this Kodi shows up in TunerBox's **Setup › Tuners**.

If TunerBox's **Require pairing** setting is on, watching still works, but deleting a recording needs a paired device. Pairing from Kodi isn't supported yet.

## Good to know

* **Channel numbers in Kodi's TV section** come from TunerBox. Kodi only reads them when it first loads the channels, so if you set up IPTV Simple by hand before, the numbers may show as 1, 2, 3… Fix it with **Settings › PVR & Live TV › General › Clear data**, then run **Set up Kodi's TV guide** again.
* **Channel names** in Kodi's TV section show without the number in front with TunerBox releases after 1.10.2. With 1.10.2 and older they read "5 WXMI".
* **On Demand** plays as a stream from where you start it, so Kodi can't show the length or skip ahead within a title. Resume works: you're asked whether to resume or start over.
* **Recordings** play as normal files, so skipping, the progress bar and Kodi's own resume all work.

## Experimental: TunerBox's own screens

`script.tunerbox.tv` ("TunerBox TV (experimental)", on the `experimental` branch) shows TunerBox's TV screens in Kodi in place of Kodi's lists: Home with its rows, the guide grid, On Demand, Sports & Events, Recordings, Search, the Main Menu, and the channel banner over the picture. It installs beside the TunerBox add-on and uses its server address if its own setting is empty. Open it from **Add-ons › Program add-ons** (or Video add-ons). To have it open by itself whenever Kodi starts, like a cable box coming on, turn on **Open when Kodi starts** in its settings.

While watching: **Up/Down** or **Channel +/−** change channel, **0–9** tune, **OK** shows the banner and a second **OK** opens the guide, **Left** goes to the last channel, **Menu** opens the Main Menu, **Back** goes to Home with the channel still playing. With a keyboard, TunerBox's letters work where Kodi leaves them free: **G** guide, **H** Home, **O** On Demand, **T** Sports & Events, **D** Recordings, **/** search, **V** favorites in the guide, **\*** or **A** favorite / My List. The full list is under **Menu › Remote buttons and shortcuts**.

As on TunerBox's TV page, a channel that drops is reconnected, then its backup feeds are tried (the channel's **Menu › Switch feed** picks one yourself); a channel showing sound with no picture is asked for again as H.264; and when nothing plays it says why: no signal, every connection in use (and by what), or stopped in Setup › Tuners. Playing a movie, show or recording: **Left/Right** go back 10 s / ahead 30 s (presses in a row add up, holding goes faster), **Channel +/−** 5 minutes, and **Menu** picks the audio track and subtitles. On Demand streams aren't seekable, so a skip starts the stream again from the new point, as TunerBox's TV page does. The guide marks shows set to record (●, ●● for a series, ● REC while recording).

From outside your home, through a reverse proxy that asks for a login (nginx with `auth_basic` in front of TunerBox, say): put the proxy's full address (`https://tv.example.com`) in the add-on's **TunerBox address**, and its **Username** and **Password** in the settings below it, or enter them when the add-on asks. Its own requests send them, and the streams it plays have them in the address (Kodi leaves them out of its log). TunerBox itself needs no change. The password is kept in the add-on's settings on that Kodi. Kodi's own TV section (the TunerBox add-on's IPTV Simple setup) doesn't work through such a proxy.

Not there yet: multiview, game stats, catch-up, reminders, pausing live TV, and TunerBox's own fonts and genre colours on Home. Keys Kodi keeps for itself (S, E and the remote's Guide button, which open Kodi's own screens) can't be used.

## Development

The add-on is plain Python (3.8, as Kodi 20 and 21 embed) with no dependencies beyond Kodi.

```
plugin.video.tunerbox/      the add-on
  resources/lib/tunerbox/
    client.py               TunerBox's API (no Kodi imports)
    menus.py                each page as a list of items (no Kodi imports)
    pvr.py                  PVR IPTV Simple Client settings
    router.py               Kodi: runs the page or action in the URL
script.tunerbox.tv/          the experimental screens add-on
  resources/lib/tbtv/
    model.py                what each screen shows, as data (no Kodi imports)
    keys.py                 Kodi's buttons -> TunerBox's (no Kodi imports)
    ui.py                   the screens (Kodi's WindowXML) and app.py, which moves between them
  resources/skins/Default/  the screens' layouts; media/ is drawn by tools/make_tv_media.py
repository.tunerbox/        the Kodi repository add-on
tests/                      pytest, with stand-ins for Kodi's modules and a fake TunerBox
tools/build.py              builds dist/: the add-on zips and the repository files
```

```
pip install pytest
python -m pytest -q
python tools/build.py
```

The routes the add-on calls are listed in TunerBox's `tests/test_kodi_contract.py`, so TunerBox's own tests fail if one of them is removed or renamed.

To release, set the new version in `plugin.video.tunerbox/addon.xml`, commit, and push a tag with that version (`v0.1.0`). GitHub Actions tests it, builds the zip and publishes the release. The experiment is released the same way from its own version in `script.tunerbox.tv/addon.xml` and a `tv-` tag (`tv-v0.0.2`), as a pre-release.

To try it in a real Kodi without installing, link `plugin.video.tunerbox` into a portable Kodi's `portable_data/addons/` folder and enable it under **Add-ons › My add-ons**.
