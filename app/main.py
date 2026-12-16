from __future__ import annotations

import re
from pathlib import Path
from time import monotonic
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from starlette.middleware.trustedhost import TrustedHostMiddleware
from app.services.discovery import discover_packs
from app.services.tlauncher import available_versions, can_select_version, installed_version, launcher_installed, open_tlauncher, launcher_running, launcher_window, version_details
from app.services.process_guard import ProcessCheckError, game_running, process_snapshot
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import BASE_DIR, DOWNLOADS_DIR, DEFAULT_MC_ROOT, DEFAULT_PROFILES_DIR, DEFAULT_STATE_FILE
from app.models import (
    EditProfileRequest,
    ImportPathRequest,
    JobStatus,
    ModItem,
    ProfileInfo,
    SaveCurrentRequest,
    SystemStatus,
    ToggleModRequest,
    ToggleProfileRequest,
)
from app.services.importers import ImportManager
from app.services.profile_manager import ProfileManager, SwitcherError


def create_app(
    mc_root: Optional[Path] = None,
    profiles_dir: Optional[Path] = None,
    state_file: Optional[Path] = None,
    running_checker=None,
) -> FastAPI:
    """Create configured FastAPI application for Minecraft Mod Switcher."""
    app = FastAPI(title="MC Mod Switcher", version="1.1.0")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
    @app.middleware("http")
    async def protect_local_api(request: Request, call_next):
        if request.url.path.startswith("/api/"):
            origin = request.headers.get("origin")
            local_origin = f"{request.url.scheme}://{request.url.netloc}"
            if request.headers.get("sec-fetch-site") in {"cross-site", "same-site"} or (
                origin is not None and origin != local_origin
            ):
                return JSONResponse({"detail": "Open ModSwitch from its local app window."}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    pm = ProfileManager(
        mc_root=mc_root or DEFAULT_MC_ROOT,
        profiles_dir=profiles_dir or DEFAULT_PROFILES_DIR,
        state_file=state_file or DEFAULT_STATE_FILE,
        running_checker=running_checker,
    )
    importer = ImportManager(pm)

    app.state.pm = pm
    app.state.importer = importer

    static_dir = BASE_DIR / "static"
    if static_dir.is_dir():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(static_dir / "index.html")

    @app.get("/api/instance")
    def instance():
        return {"directory": str(BASE_DIR)}

    @app.get("/api/import/candidates")
    def import_candidates():
        return discover_packs([DOWNLOADS_DIR])

    last_start = None

    @app.get("/api/tlauncher/window")
    def window_status():
        return {"visible": launcher_window()}

    @app.post("/api/tlauncher/open")
    def launch(request: Request, profile_id: Optional[str] = None):
        nonlocal last_start
        if request.headers.get("X-ModSwitch") != "1":
            raise HTTPException(403, "Open TLauncher from ModSwitch.")
        switched = False
        try:
            with pm._lock:
                pm._assert_no_recovery()
                snapshot = process_snapshot()
                if (running_checker(pm.mc_root) if running_checker else game_running(pm.mc_root, snapshot)):
                    raise HTTPException(409, "Minecraft is already running.")
                running = launcher_running(snapshot)
                visible = launcher_window(focus=True)
                busy_starting = last_start is not None and monotonic() - last_start < 45
                state = pm._read_state()
                active = state.get("active_profile_id")
                meta = state["profiles"].get(profile_id if profile_id is not None else active, {})
                version = installed_version(pm.mc_root, meta.get("loader", ""), meta.get("mc_version", ""),
                                            meta.get("tlauncher_version"))
                if profile_id is not None:
                    if not meta:
                        raise HTTPException(404, "Profile not found.")
                    if running or visible or busy_starting:
                        raise HTTPException(409, "Close TLauncher and finish any launcher startup before switching and opening.")
                    if not launcher_installed(pm.mc_root):
                        raise HTTPException(404, "TLauncher.exe is missing.")
                    if not version or not re.fullmatch(r"[a-zA-Z0-9 ._+-]+", version):
                        raise HTTPException(409, "Install the pack's loader in TLauncher or choose its exact entry in Edit.")
                    if not can_select_version(pm.mc_root):
                        raise HTTPException(409, "Open TLauncher once and close it to create its version settings.")
                    pm.activate_profile(profile_id)
                    switched = profile_id != active
                elif not (running or visible) and busy_starting:
                    return {"started": False, "visible": False, "message": "TLauncher startup was already requested."}
                result = open_tlauncher(pm.mc_root, version, running=bool(running or visible),
                                        require_selection=profile_id is not None)
                if result["started"]:
                    last_start = monotonic()
                return {**result, "visible": visible, "switched": switched}
        except ProcessCheckError as exc:
            raise HTTPException(409, str(exc)) from exc
        except SwitcherError as exc:
            raise HTTPException(exc.status_code, str(exc)) from exc
        except OSError as exc:
            prefix = "Pack switched. " if switched else ""
            raise HTTPException(500, f"{prefix}TLauncher could not be opened: {exc}") from exc

    @app.get("/api/status", response_model=SystemStatus)
    def get_status() -> SystemStatus:
        status = pm.get_status()
        status.tlauncher_installed = launcher_installed(pm.mc_root)
        status.tlauncher_versions = available_versions(pm.mc_root)
        status.tlauncher_configured = can_select_version(pm.mc_root)
        return status

    @app.post("/api/recovery/restore")
    def restore_switch():
        try:
            pm.recover_switch()
            return {"restored": True}
        except SwitcherError as exc:
            raise HTTPException(exc.status_code, str(exc)) from exc

    def selected_version(version):
        if version not in available_versions(pm.mc_root):
            raise HTTPException(422, "Choose an installed TLauncher version.")
        return version_details(pm.mc_root, version)

    @app.patch("/api/profiles/{profile_id}", response_model=list[ProfileInfo])
    def edit_profile(profile_id: str, req: EditProfileRequest):
        fields = req.model_dump(exclude_unset=True)
        fields["name"] = req.name.strip()
        if not fields["name"]:
            raise HTTPException(422, "Enter a profile name.")
        if req.tlauncher_version:
            fields.update(selected_version(req.tlauncher_version))
        else:
            for key in ("mc_version", "loader"):
                if key in fields:
                    fields[key] = (fields[key] or "").strip()
                    if not fields[key]:
                        raise HTTPException(422, "Enter a Minecraft version and loader.")
        try:
            return pm.edit_profile(profile_id, fields)
        except SwitcherError as exc:
            raise HTTPException(exc.status_code, str(exc)) from exc

    @app.get("/api/profiles", response_model=list[ProfileInfo])
    def list_profiles() -> list[ProfileInfo]:
        return pm.list_profiles()

    @app.post("/api/profiles/snapshot", response_model=ProfileInfo)
    def snapshot_current(req: SaveCurrentRequest) -> ProfileInfo:
        version = (selected_version(req.tlauncher_version) if req.tlauncher_version else
                   {"mc_version": req.mc_version, "loader": req.loader})
        try:
            return pm.snapshot_current_as_active(name=req.name, **version)
        except SwitcherError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    @app.post("/api/profiles/{profile_id}/toggle", response_model=list[ProfileInfo])
    def toggle_profile(profile_id: str, req: ToggleProfileRequest) -> list[ProfileInfo]:
        try:
            return pm.toggle_profile(profile_id, req.enabled)
        except SwitcherError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    @app.post("/api/profiles/deactivate", response_model=list[ProfileInfo])
    def deactivate_all() -> list[ProfileInfo]:
        try:
            pm.deactivate_active_profile()
            return pm.list_profiles()
        except SwitcherError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    @app.delete("/api/profiles/{profile_id}", response_model=list[ProfileInfo])
    def delete_profile(profile_id: str) -> list[ProfileInfo]:
        try:
            return pm.delete_profile(profile_id)
        except SwitcherError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    @app.get("/api/mods", response_model=list[ModItem])
    def list_mods() -> list[ModItem]:
        return pm.list_active_mods()

    @app.post("/api/mods/toggle", response_model=list[ModItem])
    def toggle_mod(req: ToggleModRequest) -> list[ModItem]:
        try:
            return pm.toggle_single_mod(req.filename, req.enabled)
        except SwitcherError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    @app.post("/api/import", response_model=JobStatus)
    def start_import(req: ImportPathRequest) -> JobStatus:
        try:
            return importer.start_import(req.source_path, req.name)
        except SwitcherError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    @app.get("/api/jobs", response_model=list[JobStatus])
    def list_jobs() -> list[JobStatus]:
        return importer.list_jobs()

    @app.get("/api/jobs/{job_id}", response_model=JobStatus)
    def get_job(job_id: str) -> JobStatus:
        job = importer.get_job(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        return job

    return app


app = create_app()
