# tests/integration/test_registry.py

import shutil
import yaml
import pytest

from tests.integration.conftest import get_itest_xdg_dirs, run_debox, run_podman


pytestmark = pytest.mark.integration


def test_registry_build_pull_rm_prune(ensure_podman, shared_tmp_dir):
    image_name = "debox-itest-reg-img"
    local_tag = f"localhost/{image_name}:latest"
    cfg_path = shared_tmp_dir / f"{image_name}.yml"
    cfg_path.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "image_name": image_name,
                "image": {"base": "debian:stable-slim", "packages": []},
            },
            sort_keys=False,
        )
    )

    cfg_home, _, _ = get_itest_xdg_dirs()
    img_cfg_dir = cfg_home / "debox" / "images" / image_name

    try:
        # Clean start
        run_debox("image", "rm", image_name, check=False)
        run_podman("rmi", "-f", local_tag, check=False)

        # Build & push
        build_res = run_debox("image", "build", str(cfg_path), check=False)
        assert build_res.returncode == 0, build_res.stdout + build_res.stderr

        list_res = run_debox("image", "list", check=False)
        assert list_res.returncode == 0
        assert f"{image_name}:latest" in list_res.stdout

        # Delete locally and restore via pull
        run_podman("rmi", local_tag)
        pull_res = run_debox("image", "pull", image_name, check=False)
        assert pull_res.returncode == 0, pull_res.stdout + pull_res.stderr

        inspect_res = run_podman("image", "inspect", local_tag, check=False)
        assert inspect_res.returncode == 0

        # Remove local state file to exercise API fallback during image rm
        state_file = img_cfg_dir / ".last_applied_state.json"
        if state_file.exists():
            state_file.unlink()

        rm_res = run_debox("image", "rm", image_name, check=False)
        assert rm_res.returncode == 0, rm_res.stdout + rm_res.stderr

        # Prune should succeed cleanly
        prune_res = run_debox("image", "prune", check=False)
        assert prune_res.returncode == 0, prune_res.stdout + prune_res.stderr
    finally:
        run_debox("image", "rm", image_name, check=False)
        run_podman("rmi", "-f", local_tag, check=False)
        if img_cfg_dir.exists():
            shutil.rmtree(img_cfg_dir, ignore_errors=True)


def test_registry_nonexistent_operations_fail(ensure_podman):
    assert run_debox("image", "push", "debox-itest-does-not-exist", check=False).returncode != 0
    assert run_debox("image", "pull", "debox-itest-does-not-exist", check=False).returncode != 0
    assert run_debox("image", "rm", "debox-itest-does-not-exist", check=False).returncode != 0


def test_auto_restore_missing_container_on_run(test_base_image, app_factory):
    app_name = "debox-itest-restore"
    cfg_path = app_factory(
        app_name,
        {
            "version": 1,
            "app_name": "Restore Test",
            "container_name": app_name,
            "image": {"base": test_base_image, "packages": []},
            "runtime": {"default_exec": "sh -c 'echo restored-ok'"},
            "integration": {"desktop_integration": False},
            "permissions": {"network": False, "gpu": False, "sound": False, "system_dbus": False},
        },
    )

    install_res = run_debox("install", "--config", str(cfg_path), check=False)
    assert install_res.returncode == 0, install_res.stdout + install_res.stderr

    # Delete container and local image behind Debox's back
    run_podman("rm", "-f", app_name)
    run_podman("rmi", "-f", f"localhost/{app_name}:latest")

    # Running should pull from registry, recreate container, and execute
    run_res = run_debox("run", app_name, check=False)
    assert run_res.returncode == 0, run_res.stdout + run_res.stderr
    assert "restored-ok" in run_res.stdout
