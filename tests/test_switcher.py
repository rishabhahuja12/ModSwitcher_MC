import json
import socket
import threading
import time
import zipfile
from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.importers import ImportManager
from app.services.profile_manager import ConflictError, ProfileManager, ValidationError


@pytest.fixture()
def sandbox(tmp_path: Path):
    mc = tmp_path / ".minecraft"
    profiles = tmp_path / "profiles"
    state = tmp_path / "state.json"
    (mc / "mods").mkdir(parents=True)
    (mc / "config").mkdir(parents=True)
    (mc / "shaderpacks").mkdir(parents=True)
    (mc / "saves" / "MyWorld").mkdir(parents=True)
    (mc / "saves" / "MyWorld" / "level.dat").write_bytes(b"world")
    (mc / "shaderpacks" / "ComplementaryUnbound_r5.9.3.zip").write_bytes(b"personal")
    return mc, profiles, state


def test_profile_toggle_on_off_and_switch(sandbox):
    mc, profiles, state = sandbox
    pm = ProfileManager(mc, profiles, state, running_checker=lambda _: False)

    # Seed an active setup in .minecraft
    (mc / "mods" / "horror_a.jar").write_bytes(b"jar-a")
    (mc / "config" / "horror.toml").write_text("x=1", encoding="utf-8")
    (mc / "shaderpacks" / "Hysteria.zip").write_bytes(b"shader-h")

    p1 = pm.snapshot_current_as_active("Horrorland 2", mc_version="1.21.1", loader="neoforge-21.1.267")
    assert p1.is_active is True
    assert p1.mod_count == 1

    # Turn OFF: .minecraft/mods & config are moved out, personal files stay untouched
    pm.toggle_profile(p1.id, False)
    assert list((mc / "mods").iterdir()) == []
    assert not (mc / "config").exists()
    assert not (mc / "shaderpacks" / "Hysteria.zip").exists()
    assert (mc / "shaderpacks" / "ComplementaryUnbound_r5.9.3.zip").is_file()
    assert (mc / "saves" / "MyWorld" / "level.dat").is_file()

    # Create a second stored profile
    p2_dir = profiles / "zombie-invade"
    (p2_dir / "mods").mkdir(parents=True)
    (p2_dir / "mods" / "zombie_b.jar").write_bytes(b"jar-b")
    (p2_dir / "config").mkdir(parents=True)
    (p2_dir / "config" / "zombie.toml").write_text("z=2", encoding="utf-8")
    p2 = pm.register_stored_profile("Zombie Invade", mc_version="1.20.1", loader="forge", profile_id="zombie-invade")
    assert p2.is_active is False

    # Turn P2 ON, then directly switch to P1 ON
    pm.toggle_profile(p2.id, True)
    assert [profile.id for profile in pm.list_profiles()] == [p1.id, p2.id]
    assert (mc / "mods" / "zombie_b.jar").is_file()
    assert not (mc / "mods" / "horror_a.jar").exists()

    pm.toggle_profile(p1.id, True)
    assert (mc / "mods" / "horror_a.jar").is_file()
    assert not (mc / "mods" / "zombie_b.jar").exists()
    assert (mc / "shaderpacks" / "Hysteria.zip").is_file()


def test_single_mod_toggle_and_minecraft_running_lock(sandbox):
    mc, profiles, state = sandbox
    running = {"flag": False}
    pm = ProfileManager(mc, profiles, state, running_checker=lambda _: running["flag"])

    (mc / "mods" / "opt_mod.jar").write_bytes(b"mod")
    pm.snapshot_current_as_active("Pack", mc_version="1.21.1", loader="neoforge")

    mods = pm.toggle_single_mod("opt_mod.jar", False)
    assert len(mods) == 1
    assert mods[0].enabled is False
    assert (mc / "disabled_mods" / "opt_mod.jar").is_file()
    assert not (mc / "mods" / "opt_mod.jar").exists()

    # When Minecraft is running, switching or toggling must be rejected with ConflictError
    running["flag"] = True
    with pytest.raises(ConflictError):
        pm.toggle_single_mod("opt_mod.jar", True)
    with pytest.raises(ConflictError):
        pm.deactivate_active_profile()


def test_path_traversal_rejected(sandbox):
    mc, profiles, state = sandbox
    pm = ProfileManager(mc, profiles, state, running_checker=lambda _: False)
    with pytest.raises(ValidationError):
        pm.toggle_single_mod("../evil.jar", False)
    with pytest.raises(ValidationError):
        pm.delete_profile("../outside")


def test_backup_zip_import_and_api(sandbox, tmp_path: Path):
    mc, profiles, state = sandbox
    zip_path = tmp_path / "MyBackupPack.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("mods/coolmod.jar", b"PK\x03\x04fakejar")
        zf.writestr("config/cool.toml", b"enabled = true\n")
        zf.writestr("shaderpacks/PackShader.zip", b"shader")

    app = create_app(mc_root=mc, profiles_dir=profiles, state_file=state, running_checker=lambda _: False)
    client = TestClient(app)

    r = client.post("/api/import", json={"source_path": str(zip_path), "name": "Backup Test"})
    assert r.status_code == 200
    job_id = r.json()["job_id"]

    for _ in range(30):
        jr = client.get(f"/api/jobs/{job_id}").json()
        if jr["status"] != "running":
            break
        time.sleep(0.05)
    assert jr["status"] == "done"
    pid = jr["profile_id"]

    # Toggle imported profile ON via API
    tr = client.post(f"/api/profiles/{pid}/toggle", json={"enabled": True})
    assert tr.status_code == 200
    assert (mc / "mods" / "coolmod.jar").is_file()
    assert (mc / "shaderpacks" / "PackShader.zip").is_file()

    # Toggle OFF via API
    tr2 = client.post(f"/api/profiles/{pid}/toggle", json={"enabled": False})
    assert tr2.status_code == 200
    assert not (mc / "mods" / "coolmod.jar").exists()
    assert (mc / "shaderpacks" / "ComplementaryUnbound_r5.9.3.zip").is_file()


def test_playwright_ui_live_toggle(sandbox):
    from playwright.sync_api import sync_playwright

    mc, profiles, state = sandbox
    (mc / "mods" / "dweller.jar").write_bytes(b"jar1")
    (mc / "mods" / "shaders_mod.jar").write_bytes(b"jar2")
    app = create_app(mc_root=mc, profiles_dir=profiles, state_file=state, running_checker=lambda _: False)
    app.state.pm.snapshot_current_as_active("Horrorland UI Test", mc_version="1.21.1", loader="neoforge-21.1.267")
    (profiles / "second-pack" / "mods").mkdir(parents=True)
    (profiles / "second-pack" / "mods" / "second.jar").write_bytes(b"jar3")
    app.state.pm.register_stored_profile("Second Pack", profile_id="second-pack")

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(40):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                break
        except OSError:
            time.sleep(0.05)

    console_errors = []
    page_errors = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: page_errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")

            assert "Horrorland UI Test" in page.inner_text("#hero-active-name")
            assert page.inner_text("#hero-enabled-count") == "2"

            # Toggle profile OFF via the visible toggle switch label
            page.locator(".profile-card .toggle-switch").first.click()
            page.wait_for_function("document.getElementById('hero-enabled-count').textContent === '0'")
            assert list((mc / "mods").iterdir()) == []

            # Toggle profile back ON via the visible toggle switch label
            page.locator(".profile-card .toggle-switch").first.click()
            page.wait_for_function("document.getElementById('hero-enabled-count').textContent === '2'")
            assert (mc / "mods" / "dweller.jar").is_file()

            cards = page.locator(".profile-card")
            ids = cards.evaluate_all("(cards) => cards.map(card => card.dataset.profileId)")
            second = cards.nth(1)
            before = second.bounding_box()
            second.locator(".toggle-switch").click()
            page.wait_for_function("document.getElementById('hero-active-name').textContent === 'Second Pack'")
            assert cards.evaluate_all("(cards) => cards.map(card => card.dataset.profileId)") == ids
            after = second.bounding_box()
            assert (after["x"], after["y"]) == (before["x"], before["y"])


            # Switch to Individual Mods tab and toggle one mod OFF
            page.click("#nav-mods")
            page.wait_for_selector(".mod-row .toggle-switch")
            page.locator(".mod-row .toggle-switch").first.click()
            page.wait_for_function("document.getElementById('hero-disabled-count').textContent === '1'")

            browser.close()
    finally:
        server.should_exit = True
        t.join(timeout=3)

    assert console_errors == []
    assert page_errors == []

def test_switch_collision_restores_both_packs(sandbox):
    mc, profiles, state = sandbox
    pm = ProfileManager(mc, profiles, state, running_checker=lambda _: False)
    (mc / "mods" / "a.jar").write_bytes(b"A")
    active = pm.snapshot_current_as_active("First")
    other = profiles / "second"
    (other / "mods").mkdir(parents=True)
    (other / "mods" / "b.jar").write_bytes(b"B")
    (other / "shaderpacks").mkdir()
    colliding = "ComplementaryUnbound_r5.9.3.zip"
    (other / "shaderpacks" / colliding).write_bytes(b"Pack shader")
    pm.register_stored_profile("Second", profile_id="second")
    with pytest.raises(ConflictError):
        pm.activate_profile("second")
    assert json.loads(state.read_text())["active_profile_id"] == active.id
    assert (mc / "mods" / "a.jar").read_bytes() == b"A"
    assert (other / "mods" / "b.jar").read_bytes() == b"B"
    assert (mc / "shaderpacks" / colliding).read_bytes() == b"personal"
    assert (other / "shaderpacks" / colliding).read_bytes() == b"Pack shader"


def test_tlauncher_selection(sandbox, monkeypatch):
    from app.services import tlauncher
    mc, _, _ = sandbox
    version = "Forge 1.20.1"
    installed = mc / "versions" / version
    installed.mkdir(parents=True)
    (installed / (version + ".json")).write_text("{}")
    assert tlauncher.installed_version(mc, version, "1.20.1") == version
    assert tlauncher.installed_version(mc, "forge-47.0.0", "1.20.1") is None
    (mc / "TLauncher.exe").touch()
    settings = mc.parent / ".tlauncher" / "tlauncher-2.0.properties"
    settings.parent.mkdir()
    original = b"# settings\r\nlogin.version.game=other\r\nminecraft.memory.ram3=7168\r\n"
    settings.write_bytes(original)
    launches = []
    monkeypatch.setattr(tlauncher.subprocess, "Popen", lambda args, cwd: launches.append((args, cwd)))
    monkeypatch.setattr(tlauncher, "launcher_running", lambda: True)
    assert "already open" in tlauncher.open_tlauncher(mc, version)["message"]
    assert settings.read_bytes() == original and launches == []
    monkeypatch.setattr(tlauncher, "launcher_running", lambda: False)
    tlauncher.open_tlauncher(mc, version)
    assert settings.read_bytes() == original.replace(b"other", version.encode())
    assert launches == [([str(mc / "TLauncher.exe")], mc)]

def test_window_fits_work_area():
    from launcher import window_bounds

    assert window_bounds((0, 0, 1920, 1040)) == (345, 110, 1230, 820)
    assert window_bounds((0, 36, 1024, 720)) == (24, 60, 976, 636)
    assert window_bounds((-1280, 0, 0, 760)) == (-1255, 24, 1230, 712)


def test_local_api_origin_and_import_boundaries(sandbox):
    from app.services.importers import _check_download_url, _safe_target

    mc, profiles, state = sandbox
    client = TestClient(create_app(mc, profiles, state, running_checker=lambda _: False))
    assert client.get("/api/status").headers["Cache-Control"] == "no-store"
    assert client.post("/api/profiles/deactivate", headers={"Origin": "https://elsewhere.invalid"}).status_code == 403
    assert client.post("/api/profiles/deactivate", headers={"Origin": "http://testserver"}).status_code == 200
    for path in ("../outside.zip", "mods/a.jar:alternate", "mods/NUL.txt", "mods/trailing. /a.jar"):
        with pytest.raises(ValidationError):
            _safe_target(profiles, path)
    assert _safe_target(profiles, "mods/a.jar") == profiles / "mods" / "a.jar"
    with pytest.raises(ValidationError):
        _check_download_url("https://unrecognized.invalid/a.jar")
    _check_download_url("https://cdn.modrinth.com/data/example/a.jar")

def test_startup_recovers_interrupted_switch(sandbox):
    from app.services.profile_manager import SwitchMoves, write_json

    mc, profiles, state = sandbox
    pm = ProfileManager(mc, profiles, state, running_checker=lambda _: False)
    (mc / "mods" / "old.jar").write_bytes(b"old")
    active = pm.snapshot_current_as_active("Original")
    target = profiles / "replacement"
    (target / "mods").mkdir(parents=True)
    (target / "mods" / "new.jar").write_bytes(b"new")
    pm.register_stored_profile("Replacement", profile_id=target.name)

    write_json(pm.journal, "interrupted")
    moves = SwitchMoves(pm.journal, (mc, profiles))
    moves.move(mc / "mods", profiles / active.id / "mods")
    moves.move(target / "mods", mc / "mods")
    # A crash after the journal write but before the file operation.
    moves._record("mkdir", mc / "unfinished")

    restarted = create_app(mc, profiles, state, running_checker=lambda _: False)
    client = TestClient(restarted)
    assert client.get("/api/status").json()["recovery_required"]
    assert client.post("/api/profiles/replacement/toggle", json={"enabled": True}).status_code == 409
    assert client.post("/api/recovery/restore").status_code == 200
    assert client.post("/api/recovery/restore").status_code == 200
    status = client.get("/api/status").json()
    assert not status["recovery_required"] and status["active_profile_id"] == active.id
    assert (mc / "mods" / "old.jar").read_bytes() == b"old"
    assert (target / "mods" / "new.jar").read_bytes() == b"new"
    assert not pm.journal.exists()


def test_restart_does_not_undo_committed_switch(sandbox, monkeypatch):
    mc, profiles, state = sandbox
    pm = ProfileManager(mc, profiles, state, running_checker=lambda _: False)
    (mc / "mods" / "old.jar").write_bytes(b"old")
    active = pm.snapshot_current_as_active("Original")
    original_unlink = Path.unlink

    def leave_journal(path, *args, **kwargs):
        if path == pm.journal:
            raise PermissionError("simulate leaving the completed journal")
        return original_unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", leave_journal)
        pm.deactivate_active_profile()

    restarted = ProfileManager(mc, profiles, state, running_checker=lambda _: False)
    assert pm.journal.exists() and not restarted.get_status().recovery_required
    restarted.recover_switch()
    assert (profiles / active.id / "mods" / "old.jar").read_bytes() == b"old"
    assert not (mc / "mods" / "old.jar").exists()


def test_edit_then_switch_and_open(sandbox, monkeypatch):
    import app.main as main_module
    from app.services import tlauncher

    mc, profiles, state = sandbox
    application = create_app(mc, profiles, state, running_checker=lambda _: False)
    pm = application.state.pm
    (mc / "mods" / "old.jar").write_bytes(b"old")
    active = pm.snapshot_current_as_active("Original")
    (profiles / "second" / "mods").mkdir(parents=True)
    (profiles / "second" / "mods" / "new.jar").write_bytes(b"new")
    pm.register_stored_profile("Second", profile_id="second")
    version = "Forge 1.20.1"
    version_dir = mc / "versions" / version
    version_dir.mkdir(parents=True)
    (version_dir / (version + ".json")).write_text("{}")
    (mc / "TLauncher.exe").touch()
    settings = tlauncher.launcher_properties(mc)
    settings.parent.mkdir()
    settings.write_bytes(b"login.version.game=other\r\n")
    launches = []
    monkeypatch.setattr(main_module, "process_snapshot", lambda: [])
    monkeypatch.setattr(main_module, "launcher_window", lambda focus=False: False)
    monkeypatch.setattr(tlauncher.subprocess, "Popen", lambda args, cwd: launches.append(args))
    client = TestClient(application)
    url = "/api/tlauncher/open?profile_id=second"
    headers = {"X-ModSwitch": "1"}
    assert client.post(url, headers=headers).status_code == 409
    assert pm.get_status().active_profile_id == active.id
    fields = {"name": "Updated", "mc_version": "1.20.1", "loader": "Forge", "tlauncher_version": version}
    edited = client.patch("/api/profiles/second", json=fields)
    assert edited.status_code == 200
    assert [p["id"] for p in edited.json()] == [active.id, "second"]
    assert edited.json()[1]["name"] == "Updated"
    result = client.post(url, headers=headers)
    assert result.status_code == 200 and result.json()["switched"]
    assert launches == [[str(mc / "TLauncher.exe")]]
    assert settings.read_bytes() == b"login.version.game=Forge 1.20.1\r\n"
    assert (mc / "mods" / "new.jar").read_bytes() == b"new"
