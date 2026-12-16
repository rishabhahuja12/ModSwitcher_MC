from typing import Literal, Optional
from pydantic import BaseModel, Field


class ProfileInfo(BaseModel):
    """Represents a stored or active modpack profile."""

    id: str
    name: str
    loader: str = "NeoForge / Forge"
    mc_version: str = "1.21.1"
    mod_count: int = 0
    disabled_count: int = 0
    size_mb: float = 0.0
    is_active: bool = False
    created_at: str
    source: str = "local"
    tlauncher_version: Optional[str] = None


class ModItem(BaseModel):
    """Represents an individual mod JAR inside the active .minecraft setup."""

    filename: str
    display_name: str
    enabled: bool
    size_kb: float


class SystemStatus(BaseModel):
    """Live environment health and active toggle summary."""

    mc_root: str
    mc_exists: bool
    recovery_required: bool = False
    tlauncher_installed: bool = False
    tlauncher_versions: list[str] = Field(default_factory=list)
    tlauncher_configured: bool = False
    process_check_error: Optional[str] = None
    minecraft_running: bool
    active_profile_id: Optional[str] = None
    active_profile_name: Optional[str] = None
    active_mods_count: int = 0
    disabled_mods_count: int = 0
    free_disk_gb: float = 0.0
    free_ram_gb: float = 0.0
    total_ram_gb: float = 0.0


class SaveCurrentRequest(BaseModel):
    """Request to snapshot the currently active .minecraft mod setup into a named profile."""

    name: str = Field(..., min_length=1, max_length=64)
    mc_version: str = Field(default="1.21.1", max_length=32)
    loader: str = Field(default="NeoForge", max_length=32)
    tlauncher_version: Optional[str] = Field(default=None, max_length=120)


class EditProfileRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    mc_version: Optional[str] = Field(default=None, min_length=1, max_length=32)
    loader: Optional[str] = Field(default=None, min_length=1, max_length=32)
    tlauncher_version: Optional[str] = Field(default=None, max_length=120)


class ImportPathRequest(BaseModel):
    """Request to import a modpack from a .zip, .mrpack, or local CurseForge instance folder."""

    source_path: str = Field(..., min_length=1)
    name: Optional[str] = Field(default=None, max_length=64)


class ToggleProfileRequest(BaseModel):
    """Explicit target state for toggling a profile."""

    enabled: bool


class ToggleModRequest(BaseModel):
    """Explicit target state for toggling a single mod JAR."""

    filename: str = Field(..., min_length=1)
    enabled: bool


class JobStatus(BaseModel):
    """Tracks background modpack import progress."""

    job_id: str
    name: str
    status: Literal["running", "done", "failed"]
    progress: int = 0
    total: int = 0
    message: str = ""
    profile_id: Optional[str] = None
    error: Optional[str] = None
