from pathlib import Path

from playwright.sync_api import sync_playwright


def test_launch_progress_and_lazy_mod_list():
    static = Path(__file__).resolve().parents[1] / "static"
    calls = []
    status = dict(active_mods_count=314, disabled_mods_count=0, mc_root="test",
                  free_disk_gb=15, active_profile_id="pack", active_profile_name="Pack",
                  tlauncher_installed=True, tlauncher_configured=True, tlauncher_versions=["Forge 1.20.1"])
    profile = dict(id="pack", name="Pack", is_active=True, loader="Forge", mc_version="1.20.1", mod_count=314, size_mb=50)
    mods = [dict(filename=f"mod-{n}.jar", display_name=f"Mod {n}", enabled=True, size_kb=1)
            for n in range(314)]

    def respond(route):
        path = route.request.url.removeprefix("http://modswitch.test")
        calls.append(path)
        if path == "/":
            return route.fulfill(path=static / "index.html")
        if path.startswith("/static/"):
            return route.fulfill(path=static / Path(path).name)
        if path == "/api/profiles/pack" and route.request.method == "PATCH":
            profile.update(route.request.post_data_json)
            return route.fulfill(json=[profile])
        if path == "/api/recovery/restore":
            status["recovery_required"] = False
            return route.fulfill(json={"restored": True})
        if path == "/api/tlauncher/open?profile_id=pack":
            return route.fulfill(json={"visible": True, "switched": True, "message": "Started TLauncher."})
        if path == "/api/tlauncher/open":
            if calls.count(path) == 2:
                return route.fulfill(status=409, json={"detail": "Minecraft is already running."})
            return route.fulfill(json={"visible": False, "started": True, "message": "Started TLauncher."})
        responses = {"/api/status": status, "/api/profiles": [profile], "/api/jobs": [],
                     "/api/mods": mods, "/api/tlauncher/window": {"visible": True}}
        return route.fulfill(json=responses[path])

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.route("http://modswitch.test/**", respond)
        page.goto("http://modswitch.test/")
        page.wait_for_function("document.querySelector('#badge-mods').textContent === '314'")
        assert "/api/mods" not in calls
        for width in (360, 768, 1100):
            page.set_viewport_size({"width": width, "height": 680})
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), width
        page.set_viewport_size({"width": 1100, "height": 680})
        page.click("#btn-launch")
        page.get_by_text("Waiting for window…", exact=True).wait_for()
        assert page.locator("#activity-bar").is_visible()
        page.get_by_text("TLauncher window detected.", exact=False).wait_for()
        page.click("#btn-launch")
        page.get_by_text("Minecraft is already running.", exact=True).wait_for()
        assert page.locator("#btn-launch").is_enabled()
        page.click("#nav-mods")
        page.locator(".mod-row").first.wait_for()
        assert page.locator(".mod-row").count() == 60
        page.click("#more-mods")
        assert page.locator(".mod-row").count() == 120
        page.fill("#search-mods", "mod-313.jar")
        assert page.locator(".mod-row").count() == 1
        status["recovery_required"] = True
        page.reload()
        page.locator("#restore-switch").wait_for()
        assert page.get_by_role("button", name="Switch & open TLauncher").is_disabled()
        page.click("#restore-switch")
        page.locator("#recovery-banner").wait_for(state="hidden")
        page.get_by_role("button", name="Edit", exact=True).click()
        page.fill("#edit-name", "Edited Pack")
        page.select_option("#edit-version", "Forge 1.20.1")
        page.get_by_role("button", name="Save changes").click()
        page.get_by_role("heading", name="Edited Pack").wait_for()
        page.get_by_role("button", name="Switch & open TLauncher").click()
        page.get_by_text("Pack switched. Started TLauncher.", exact=False).wait_for()
        assert "/api/tlauncher/open?profile_id=pack" in calls
        browser.close()
