"""Opening apps and games (Start Menu, desktop, Steam/Epic shortcuts, Store apps) and playing
songs on YouTube."""

import json

from friday.brain.tool_router import ToolRouter
from friday.tools import system
from friday.tools.system import find_shortcuts, match_app, norm, youtube_first_video


def test_names_are_normalised():
    assert norm("Counter-Strike™ 2") == "counter strike 2"
    assert norm("Tom Clancy's Rainbow Six® Siege") == "tom clancys rainbow six siege"


def test_game_shortcuts_and_desktop_are_found(tmp_path, monkeypatch):
    menu, desk = tmp_path / "menu", tmp_path / "desk"
    (menu / "Steam").mkdir(parents=True)
    desk.mkdir()
    (menu / "Steam" / "Steam.lnk").write_bytes(b"lnk")
    (menu / "Steam" / "Counter-Strike 2.url").write_text("[InternetShortcut]\nURL=steam://rungameid/730\n")
    (menu / "Steam" / "Steam Support Center.url").write_text("[InternetShortcut]\nURL=https://help.steampowered.com\n")
    (desk / "Fortnite.url").write_text("[InternetShortcut]\nURL=com.epicgames.launcher://apps/fn?action=launch\n")
    (desk / "Uninstall Thing.lnk").write_bytes(b"lnk")
    monkeypatch.setattr(system, "START_MENUS", [menu])
    monkeypatch.setattr(system, "DESKTOPS", [desk])
    found = find_shortcuts()
    assert set(found) == {"steam", "counter strike 2", "fortnite"}   # web links and uninstallers skipped
    for q, want in [("cs2", "counter strike 2"), ("Counter Strike 2", "counter strike 2"),
                    ("open the steam app".removeprefix("open "), "steam"), ("fortnite game", "fortnite")]:
        assert match_app(q, found)[0] == want


def test_store_apps_and_steam_library_are_launchable():
    apps = {"xbox": "shell:AppsFolder\\Microsoft.GamingApp_8wekyb3d8bbwe!Microsoft.Xbox.App",
            "tom clancys rainbow six siege": "steam://rungameid/359550"}
    assert match_app("Xbox", apps)[1].startswith("shell:AppsFolder\\")
    assert match_app("siege", apps)[1] == "steam://rungameid/359550"
    assert match_app("rainbow six siege", apps)[0] == "tom clancys rainbow six siege"
    assert match_app("valorant", apps) is None


def test_youtube_first_video_skips_ads_and_decodes_titles():
    title = json.dumps("lofi hip hop radio \U0001F4DA beats")[1:-1]
    html = ('{"adSlotRenderer":{"videoId":"AAAAAAAAAAA"}} '
            '{"videoRenderer":{"videoId":"rFZHOHl-L8A","thumbnail":{},'
            f'"title":{{"runs":[{{"text":"{title}"}}]}}}}')
    assert youtube_first_video("lofi", html) == ("rFZHOHl-L8A", "lofi hip hop radio \U0001F4DA beats")
    assert youtube_first_video("x", "<html>nothing</html>") is None


async def test_play_youtube_opens_the_video(monkeypatch):
    import subprocess

    import httpx

    from friday.tools.files import FileGuard
    from friday.tools.registry import ToolRegistry

    opened, launched, searched = [], [], []
    monkeypatch.setattr(system.webbrowser, "open", opened.append)
    monkeypatch.setattr(subprocess, "Popen", launched.append)
    page = '{"videoRenderer":{"videoId":"4NRXx6U8ABQ","title":{"runs":[{"text":"Blinding Lights"}]}}}'
    real = httpx.AsyncClient

    def handler(r: httpx.Request) -> httpx.Response:
        searched.append(r.url.params["search_query"])
        return httpx.Response(200, text=page)

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    app = ("C:/Chrome/chrome_proxy.exe", ["--profile-directory=Default", "--app-id=" + "a" * 32])

    # The YouTube desktop app is installed: the video opens inside it.
    monkeypatch.setattr(system, "youtube_app", lambda: app)
    reg = ToolRegistry()
    system.register_system_tools(reg, FileGuard([]))
    out = await reg.get("system_play_youtube").fn(query="Blinding Lights on YouTube desktop app")
    assert searched == ["Blinding Lights"] and "YouTube app" in out and not opened
    assert launched == [[*app[:1], *app[1],
                         "--app-launch-url-for-shortcuts-menu-item=https://www.youtube.com/watch?v=4NRXx6U8ABQ"]]

    # Asked for the browser (or no app installed): a browser tab.
    out = await reg.get("system_play_youtube").fn(query="blinding lights", in_app=False)
    assert opened == ["https://www.youtube.com/watch?v=4NRXx6U8ABQ"] and "browser" in out
    monkeypatch.setattr(system, "youtube_app", lambda: None)
    reg2 = ToolRegistry()
    system.register_system_tools(reg2, FileGuard([]))
    await reg2.get("system_play_youtube").fn(query="blinding lights")
    assert len(opened) == 2 and len(launched) == 1


def test_youtube_query_keeps_only_what_to_play():
    clean = lambda q: " ".join(system.YT_NOISE.sub(" ", q).split())  # noqa: E731
    assert clean("Har Baar on youtube desktop app") == "Har Baar"
    assert clean("the song called Tum Hi Ho please") == "Tum Hi Ho"
    assert clean("Song 2 Blur") == "Song 2 Blur"
    assert clean("lofi hip hop in the browser") == "lofi hip hop"


def test_router_brings_system_tools_for_games_and_music():
    for text in ["open steam for me", "launch counter strike 2", "play blinding lights on youtube",
                 "play some music"]:
        assert "system" in ToolRouter().select(text, {"core", "system", "tasks"}), text
