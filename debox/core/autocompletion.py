# debox/core/autocompletion.py
"""
Provides dynamic autocompletion functions for Typer.
"""

import yaml
from typing import List

from debox.core import config_utils

def complete_container_names() -> List[str]:
    """
    Returns a list of all installed container names
    (e.g., 'debox-firefox', 'debox-vscode') for autocompletion.
    """
    container_names = []
    if not config_utils.DEBOX_APPS_DIR.is_dir():
        return []  # Return an empty list if the directory doesn't exist
    
    for app_dir in config_utils.DEBOX_APPS_DIR.iterdir():
        if app_dir.is_dir():
            config_path = app_dir / "config.yml"
            if config_path.is_file():
                try:
                    # Quickly load YAML to find only the 'container_name'
                    with open(config_path, 'r') as f:
                        config = yaml.safe_load(f)
                        if config and 'container_name' in config:
                            container_names.append(config['container_name'])
                except Exception:
                    continue  # Skip corrupted config files
    return container_names

