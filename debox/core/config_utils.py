# debox/core/config.py

from pathlib import Path
import yaml
import os

from debox.core.log_utils import log_debug, log_error

# Define constants for configuration directories (respecting XDG base dirs).
_XDG_CONFIG_HOME = Path(os.path.expanduser(os.environ.get("XDG_CONFIG_HOME", "~/.config")))
_XDG_DATA_HOME = Path(os.path.expanduser(os.environ.get("XDG_DATA_HOME", "~/.local/share")))

DEBOX_APPS_DIR = _XDG_CONFIG_HOME / "debox" / "apps"
DEBOX_IMAGES_DIR = _XDG_CONFIG_HOME / "debox" / "images"
DEBOX_HOMES_DIR = _XDG_DATA_HOME / "debox" / "homes"
DESKTOP_FILES_DIR = _XDG_DATA_HOME / "applications"
ICONS_DIR = _XDG_DATA_HOME / "icons"
PIXMAPS_DIR = _XDG_DATA_HOME / "pixmaps"
LOCAL_BIN_DIR = Path(os.path.expanduser(os.environ.get("DEBOX_BIN_DIR", "~/.local/bin")))

def load_config(config_path: Path) -> dict:
    """
    Loads and validates an application's YAML configuration file.

    Args:
        config_path: The path to the .yml file.

    Returns:
        A dictionary containing the parsed configuration.

    Raises:
        ValueError: If the file is invalid or missing required keys.
    """
    log_debug(f"-> Loading configuration from {config_path}...")
    if not config_path.is_file():
        raise ValueError(f"Configuration file not found: {config_path}")

    with open(config_path, 'r') as f:
        config = yaml.safe_load(f)

    # Basic validation to ensure required keys are present.
    required_keys = ['app_name', 'container_name', 'image']
    for key in required_keys:
        if key not in config:
            raise ValueError(f"Missing required key in config file: '{key}'")
    
    log_debug("-> Configuration loaded and validated successfully.")
    return config

def get_app_config_dir(container_name: str, create: bool = True) -> Path:
    """
    Returns the path to the application's specific config directory.
    e.g., ~/.config/debox/apps/debox-vscode/
    """
    app_dir = DEBOX_APPS_DIR / container_name
    if create:
        app_dir.mkdir(parents=True, exist_ok=True)
    return app_dir

def get_image_config_dir(image_name: str, create: bool = True) -> Path:
    """
    Returns the configuration directory for a base image (e.g. ~/.config/debox/images/debox-base).
    """
    path = DEBOX_IMAGES_DIR / image_name
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path

def get_app_home_dir(container_name: str, create: bool = True) -> Path:
    """
    Returns the path to the application's isolated home directory.
    e.g., ~/.local/share/debox/homes/debox-vscode/
    """
    home_dir = DEBOX_HOMES_DIR / container_name
    if create:
        home_dir.mkdir(parents=True, exist_ok=True)
    return home_dir
