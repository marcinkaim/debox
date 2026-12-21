# tests/integration/test_app_lifecycle.py

import pytest

from tests.integration.conftest import get_itest_xdg_dirs, run_debox, run_podman


pytestmark = pytest.mark.integration


def test_full_app_lifecycle(test_base_image, app_factory, shared_tmp_dir):
    app_name = "debox-itest-lifecycle"
    mount_dir = shared_tmp_dir / "shared_vol"
    mount_dir.mkdir()
    (mount_dir / "hello.txt").write_text("from-host")

    config = {
        "version": 1,
        "app_name": "Lifecycle Test App",
        "container_name": app_name,
        "image": {
            "base": test_base_image,
            "packages": [],
        },
        "storage": {
            "volumes": [f"{mount_dir}:/mnt/shared:ro"],
        },
        "runtime": {
            "default_exec": "sh -c 'echo default-ok'",
            "environment": {"TEST_ENV": "initial"},
        },
        "integration": {
            "desktop_integration": False,
        },
        "permissions": {
            "network": False,
            "gpu": False,
            "sound": False,
            "system_dbus": False,
        },
        "lifecycle": {
            "post_install": "echo hook-ok > \"$HOME/hook_marker.txt\"",
        },
    }

    cfg_path = app_factory(app_name, config)

    # 1. Install
    res = run_debox("install", "--config", str(cfg_path), check=False)
    assert res.returncode == 0, res.stdout + res.stderr

    # 2. List
    list_res = run_debox("list", check=False)
    assert list_res.returncode == 0
    assert app_name in list_res.stdout

    # 3. Run default command, env var, volume mount, post_install marker
    default_res = run_debox("run", app_name, check=False)
    assert default_res.returncode == 0
    assert "default-ok" in default_res.stdout

    check_res = run_debox(
        "run",
        app_name,
        "--",
        "sh",
        "-c",
        "echo ENV=$TEST_ENV; cat /mnt/shared/hello.txt; echo ''; cat $HOME/hook_marker.txt; echo persist > $HOME/user_data.txt",
        check=False,
    )
    assert check_res.returncode == 0, check_res.stdout + check_res.stderr
    assert "ENV=initial" in check_res.stdout
    assert "from-host" in check_res.stdout
    assert "hook-ok" in check_res.stdout

    # 4. Repair: recreates container without rebuilding image
    old_cid = run_podman("inspect", app_name, "--format", "{{.Id}}").stdout.strip()
    old_iid = run_podman("inspect", f"localhost/{app_name}:latest", "--format", "{{.Id}}").stdout.strip()

    repair_res = run_debox("repair", app_name, check=False)
    assert repair_res.returncode == 0, repair_res.stdout + repair_res.stderr

    new_cid = run_podman("inspect", app_name, "--format", "{{.Id}}").stdout.strip()
    new_iid = run_podman("inspect", f"localhost/{app_name}:latest", "--format", "{{.Id}}").stdout.strip()
    assert new_cid != old_cid
    assert new_iid == old_iid

    # 5. Reinstall with updated config preserves isolated home data
    updated_config = dict(config)
    updated_config["runtime"] = {
        "default_exec": "sh -c 'echo updated-ok'",
        "environment": {"TEST_ENV": "reinstalled"},
    }
    updated_cfg_path = app_factory(app_name, updated_config)

    reinstall_res = run_debox("reinstall", app_name, "--config", str(updated_cfg_path), check=False)
    assert reinstall_res.returncode == 0, reinstall_res.stdout + reinstall_res.stderr

    post_reinstall = run_debox(
        "run",
        app_name,
        "--",
        "sh",
        "-c",
        "echo ENV=$TEST_ENV; cat $HOME/user_data.txt",
        check=False,
    )
    assert post_reinstall.returncode == 0, post_reinstall.stdout + post_reinstall.stderr
    assert "ENV=reinstalled" in post_reinstall.stdout
    assert "persist" in post_reinstall.stdout

    # 6. Remove (keeps config & home) then Remove --purge (deletes everything)
    rm_res = run_debox("remove", app_name, check=False)
    assert rm_res.returncode == 0, rm_res.stdout + rm_res.stderr

    cfg_home, data_home, _ = get_itest_xdg_dirs()
    app_cfg_dir = cfg_home / "debox" / "apps" / app_name
    app_home_dir = data_home / "debox" / "homes" / app_name
    assert app_cfg_dir.is_dir()
    assert app_home_dir.is_dir()

    purge_res = run_debox("remove", app_name, "--purge", check=False)
    assert purge_res.returncode == 0, purge_res.stdout + purge_res.stderr
    assert not app_cfg_dir.exists()
    assert not app_home_dir.exists()
