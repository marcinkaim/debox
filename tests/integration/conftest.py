# tests/integration/conftest.py

import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid
import yaml
import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
BASE_IMAGE_NAME = "debox-itest-base"
BASE_IMAGE_TAG = f"localhost/{BASE_IMAGE_NAME}:latest"
_ITEST_ROOT_ENV = "DEBOX_ITEST_ROOT"


def get_itest_xdg_dirs() -> tuple[Path, Path, Path]:
    root_str = os.environ.get(_ITEST_ROOT_ENV)
    assert root_str, "itest_root fixture not initialized"
    root = Path(root_str)
    return root / "config", root / "data", root / "bin"


def run_debox(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    """Runs the repository's debox CLI directly via the current Python interpreter."""
    env = os.environ.copy()
    existing_pypath = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{REPO_ROOT}:{existing_pypath}" if existing_pypath else str(REPO_ROOT)
    env["COLUMNS"] = "240"

    if env.get(_ITEST_ROOT_ENV):
        cfg_home, data_home, bin_dir = get_itest_xdg_dirs()
        env["XDG_CONFIG_HOME"] = str(cfg_home)
        env["XDG_DATA_HOME"] = str(data_home)
        env["DEBOX_BIN_DIR"] = str(bin_dir)

    return subprocess.run(
        [sys.executable, "-m", "debox.cli", *args],
        text=True,
        capture_output=True,
        env=env,
        check=check,
    )


def run_podman(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["podman", *args],
        text=True,
        capture_output=True,
        check=check,
    )


@pytest.fixture(scope="session")
def itest_root():
    """Creates an isolated workspace under .pytest_cache/debox-itest-<id> for the test session."""
    root = REPO_ROOT / ".pytest_cache" / f"debox-itest-{uuid.uuid4().hex[:8]}"
    (root / "config").mkdir(parents=True, exist_ok=True)
    (root / "data").mkdir(parents=True, exist_ok=True)
    (root / "bin").mkdir(parents=True, exist_ok=True)
    (root / "tmp").mkdir(parents=True, exist_ok=True)
    os.environ[_ITEST_ROOT_ENV] = str(root)
    try:
        yield root
    finally:
        os.environ.pop(_ITEST_ROOT_ENV, None)
        shutil.rmtree(root, ignore_errors=True)


@pytest.fixture(scope="session")
def ensure_podman(itest_root):
    if shutil.which("podman") is None:
        pytest.skip("podman is not installed")
    res = run_podman("info", check=False)
    if res.returncode != 0:
        pytest.skip(f"podman info failed: {res.stderr.strip()}")


@pytest.fixture(scope="session")
def test_base_image(ensure_podman, itest_root):
    """Builds one lightweight debian:stable-slim base image for the whole session."""
    cfg_path = itest_root / "tmp" / f"{BASE_IMAGE_NAME}.yml"
    cfg_path.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "image_name": BASE_IMAGE_NAME,
                "image": {
                    "base": "debian:stable-slim",
                    "packages": [],
                },
            },
            sort_keys=False,
        )
    )

    # Clean any stale leftovers before building
    run_debox("image", "rm", BASE_IMAGE_NAME, check=False)
    run_podman("rmi", "-f", BASE_IMAGE_TAG, check=False)

    res = run_debox("image", "build", str(cfg_path), check=False)
    assert res.returncode == 0, f"Failed to build base test image:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"

    yield BASE_IMAGE_TAG

    # Teardown
    run_debox("image", "rm", BASE_IMAGE_NAME, check=False)
    run_podman("rmi", "-f", BASE_IMAGE_TAG, check=False)


@pytest.fixture
def shared_tmp_dir(itest_root):
    """Temporary directory inside the shared workspace (accessible to host Podman daemon)."""
    d = itest_root / "tmp" / uuid.uuid4().hex[:8]
    d.mkdir(parents=True, exist_ok=True)
    yield d
    shutil.rmtree(d, ignore_errors=True)


@pytest.fixture
def app_factory(ensure_podman, shared_tmp_dir):
    """Creates temporary app configs and guarantees full purge cleanup after each test."""
    created_apps: list[str] = []

    def _create_config(container_name: str, config: dict) -> Path:
        if container_name not in created_apps:
            created_apps.append(container_name)
        cfg_file = shared_tmp_dir / f"{container_name}.yml"
        cfg_file.write_text(yaml.safe_dump(config, sort_keys=False))
        return cfg_file

    yield _create_config

    for name in reversed(created_apps):
        run_debox("remove", name, "--purge", check=False)
        run_podman("rm", "-f", name, check=False)
        run_podman("rmi", "-f", f"localhost/{name}:latest", check=False)
