# debox/core/global_config.py
"""
Manages the global debox configuration file (e.g., ~/.config/debox/debox.conf).
"""

import os
import configparser
from pathlib import Path

# --- Constants ---
_XDG_CONFIG_HOME = Path(os.path.expanduser(os.environ.get("XDG_CONFIG_HOME", "~/.config")))
GLOBAL_CONFIG_DIR = _XDG_CONFIG_HOME / "debox"
GLOBAL_CONFIG_FILE = GLOBAL_CONFIG_DIR / "debox.conf"

# --- Registry Constants ---
# These are the defaults that will be written to the config file
DEFAULT_REGISTRY_HOST = "localhost"
DEFAULT_REGISTRY_PORT = "5000"
DEFAULT_REGISTRY_NAME = "debox-registry"
# --- End Registry Constants ---

def _load_config() -> configparser.ConfigParser:
    """Loads the config file, applying defaults if it doesn't exist."""
    config = configparser.ConfigParser()
    
    config['registry'] = {
        'host': DEFAULT_REGISTRY_HOST,
        'port': DEFAULT_REGISTRY_PORT,
        'name': DEFAULT_REGISTRY_NAME
    }
    
    if GLOBAL_CONFIG_FILE.is_file():
        config.read(GLOBAL_CONFIG_FILE)
        
    return config

def save_global_config(config: configparser.ConfigParser):
    """Saves the global config file."""
    try:
        GLOBAL_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        with open(GLOBAL_CONFIG_FILE, 'w') as f:
            config.write(f)
    except Exception as e:
        print(f"Warning: Could not save global config file: {e}")

# --- Public Getter Functions ---

def get_registry_address() -> str:
    """Gets the full registry address as seen by the Podman daemon (e.g., 'localhost:5000')."""
    config = _load_config()
    host = config.get('registry', 'host', fallback=DEFAULT_REGISTRY_HOST)
    port = config.get('registry', 'port', fallback=DEFAULT_REGISTRY_PORT)
    return f"{host}:{port}"

def is_running_in_container() -> bool:
    """Returns True when Debox itself is executing inside a container."""
    return os.environ.get("container") == "podman" or Path("/.containerenv").exists()

def get_registry_api_address() -> str:
    """
    Gets the registry address for direct HTTP API calls from the Debox process.
    When running inside a container talking to a host Podman daemon, 'localhost'
    points to the container loopback while the host registry is reachable via
    'host.containers.internal'.
    """
    config = _load_config()
    host = config.get('registry', 'host', fallback=DEFAULT_REGISTRY_HOST)
    port = config.get('registry', 'port', fallback=DEFAULT_REGISTRY_PORT)
    if host in ("localhost", "127.0.0.1") and is_running_in_container():
        host = "host.containers.internal"
    return f"{host}:{port}"

def get_registry_name() -> str:
    """Gets the name of the registry container (e.g., 'debox-registry')."""
    config = _load_config()
    return config.get('registry', 'name', fallback=DEFAULT_REGISTRY_NAME)