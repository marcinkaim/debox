# tests/integration/test_runtime_limits.py

import pytest

from tests.integration.conftest import run_debox


pytestmark = pytest.mark.integration


def _base_app_config(container_name: str, base_image: str, runtime_extra: dict | None = None) -> dict:
    runtime = {"default_exec": "true"}
    if runtime_extra:
        runtime.update(runtime_extra)
    return {
        "version": 1,
        "app_name": f"Integration Test ({container_name})",
        "container_name": container_name,
        "image": {
            "base": base_image,
            "packages": [],
        },
        "runtime": runtime,
        "integration": {
            "desktop_integration": False,
        },
        "permissions": {
            "network": False,
            "gpu": False,
            "sound": False,
            "system_dbus": False,
        },
    }


def test_init_reaps_zombies_and_default_limits(test_base_image, app_factory):
    app_name = "debox-itest-defaults"
    cfg_path = app_factory(app_name, _base_app_config(app_name, test_base_image))

    install_res = run_debox("install", "--config", str(cfg_path), check=False)
    assert install_res.returncode == 0, install_res.stdout + install_res.stderr

    # 1. Verify PID 1 is catatonit and orphaned grandchildren are reaped (0 zombies)
    zombie_probe = (
        "import os, time, pathlib\n"
        "for _ in range(10):\n"
        "    pid = os.fork()\n"
        "    if pid == 0:\n"
        "        grand = os.fork()\n"
        "        if grand == 0:\n"
        "            time.sleep(0.05)\n"
        "            os._exit(0)\n"
        "        os._exit(0)\n"
        "    os.waitpid(pid, 0)\n"
        "time.sleep(0.4)\n"
        "pid1_comm = pathlib.Path('/proc/1/comm').read_text().strip()\n"
        "zombies = []\n"
        "for p in pathlib.Path('/proc').iterdir():\n"
        "    if p.name.isdigit():\n"
        "        try:\n"
        "            stat = (p / 'stat').read_text()\n"
        "            state = stat.rsplit(')', 1)[1].split()[0]\n"
        "            if state == 'Z':\n"
        "                zombies.append(p.name)\n"
        "        except FileNotFoundError:\n"
        "            pass\n"
        "print(f'PID1={pid1_comm}')\n"
        "print(f'ZOMBIES={len(zombies)}')\n"
    )
    probe_res = run_debox("run", app_name, "--", "python3", "-c", zombie_probe, check=False)
    assert probe_res.returncode == 0, probe_res.stdout + probe_res.stderr
    assert any(f"PID1={name}" in probe_res.stdout for name in ("podman-init", "catatonit", "tini")), probe_res.stdout
    assert "ZOMBIES=0" in probe_res.stdout

    # 2. Verify default cgroup pids.max == 16384 and /dev/shm == 1024M (1g)
    limits_probe = (
        "import pathlib, shutil\n"
        "pids_max = pathlib.Path('/sys/fs/cgroup/pids.max').read_text().strip()\n"
        "shm_mb = shutil.disk_usage('/dev/shm').total // (1024 * 1024)\n"
        "print(f'PIDS_MAX={pids_max}')\n"
        "print(f'SHM_MB={shm_mb}')\n"
    )
    limits_res = run_debox("run", app_name, "--", "python3", "-c", limits_probe, check=False)
    assert limits_res.returncode == 0, limits_res.stdout + limits_res.stderr
    assert "PIDS_MAX=16384" in limits_res.stdout
    assert "SHM_MB=1024" in limits_res.stdout


def test_custom_pids_limit_and_shm_size(test_base_image, app_factory):
    app_name = "debox-itest-custom-limits"
    cfg_path = app_factory(
        app_name,
        _base_app_config(
            app_name,
            test_base_image,
            runtime_extra={"pids_limit": 4096, "shm_size": "256m"},
        ),
    )

    install_res = run_debox("install", "--config", str(cfg_path), check=False)
    assert install_res.returncode == 0, install_res.stdout + install_res.stderr

    limits_probe = (
        "import pathlib, shutil\n"
        "print('PIDS_MAX=' + pathlib.Path('/sys/fs/cgroup/pids.max').read_text().strip())\n"
        "print('SHM_MB=' + str(shutil.disk_usage('/dev/shm').total // (1024 * 1024)))\n"
    )
    res = run_debox("run", app_name, "--", "python3", "-c", limits_probe, check=False)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "PIDS_MAX=4096" in res.stdout
    assert "SHM_MB=256" in res.stdout


def test_unlimited_pids_limit(test_base_image, app_factory):
    app_name = "debox-itest-unlimited-pids"
    cfg_path = app_factory(
        app_name,
        _base_app_config(app_name, test_base_image, runtime_extra={"pids_limit": -1}),
    )

    install_res = run_debox("install", "--config", str(cfg_path), check=False)
    assert install_res.returncode == 0, install_res.stdout + install_res.stderr

    res = run_debox("run", app_name, "--", "cat", "/sys/fs/cgroup/pids.max", check=False)
    assert res.returncode == 0, res.stdout + res.stderr
    assert res.stdout.strip() == "max"
