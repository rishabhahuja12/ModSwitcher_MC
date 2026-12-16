import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_MC_ROOT = Path(os.environ.get("MODSWITCH_MC_ROOT") or
                       Path(os.environ.get("APPDATA", Path.home())) / ".minecraft").expanduser().resolve()
DOWNLOADS_DIR = Path(os.environ.get("MODSWITCH_DOWNLOADS", Path.home() / "Downloads")).expanduser()
PACKAGED = getattr(sys, "frozen", False)
DATA_DIR = DEFAULT_MC_ROOT / ".modswitch" if PACKAGED else BASE_DIR
RUNTIME_DIR = (Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ModSwitch" / "runtime"
               if PACKAGED else BASE_DIR / ".runtime")
DEFAULT_PROFILES_DIR = DATA_DIR / "profiles"
DEFAULT_STATE_FILE = DATA_DIR / "state.json"

# Folders and files inside .minecraft that belong to a modpack profile
MANAGED_DIRS: tuple[str, ...] = (
    "mods",
    "disabled_mods",
    "config",
    "kubejs",
    "journeymap",
    "global_packs",
    "patchouli_books",
    "defaultconfigs",
    "configureddefaults",
    "tacz",
    "tacz_backup",
    "CustomSkinLoader",
    "ModTranslations",
    "local",
    "data",
    "datapacks",
    "moddata",
    "automessage_data",
    "dynamic-resource-pack-cache",
    "justzoom_instance_data",
    "moonlight-global-datapacks",
    ".mixin.out",
    ".physics_mod_cache",
)

# Resourcepacks and shaderpacks are merged carefully so personal files (e.g. ComplementaryUnbound_r5.9.3.zip) stay safe
PACK_ASSET_DIRS: tuple[str, ...] = ("resourcepacks", "shaderpacks")

MANAGED_ROOT_FILES: tuple[str, ...] = (
    "emi.json",
    "knownkeys.txt",
    "rhino.local.properties",
    "defaultoptions.journal.json",
)
