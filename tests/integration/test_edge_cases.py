# tests/integration/test_edge_cases.py

import json
import os
from pathlib import Path
import subprocess
import yaml
import pytest

from tests.integration.conftest import REPO_ROOT, get_itest_xdg_dirs, run_debox, run_podman


pytestmark = pytest.mark.integration


def _minimal_app_config(container_name: str, base_image: str, **overrides) -> dict:
    cfg = {
        "version": 1,
        "app_name": f"Edge Test ({container_name})",
        "container_name": container_name,
        "image": {
            "base": base_image,
            "packages": [],
        },
        "runtime": {
            "default_exec": "true",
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
    }
    cfg.update(overrides)
    return cfg


def test_upgrade_from_0_5_5_container_via_repair(test_base_image, app_factory):
    """
    Simulates upgrading an existing Debox 0.5.5 container (no --init, default 2048 pids,
    64m /dev/shm, legacy security/needs_apply state) via `debox repair`.
    """
    app_name = "debox-itest-upgrade-055"
    cfg_path = app_factory(app_name, _minimal_app_config(app_name, test_base_image))

    res = run_debox("install", "--config", str(cfg_path), check=False)
    assert res.returncode == 0, res.stdout + res.stderr

    cfg_home, data_home, _ = get_itest_xdg_dirs()
    app_cfg_dir = cfg_home / "debox" / "apps" / app_name
    app_home_dir = data_home / "debox" / "homes" / app_name

    # Save a user file in isolated home to verify preservation
    marker = app_home_dir / "keep_me.txt"
    marker.write_text("user-state-intact")

    # Record original image ID and registry digest
    orig_iid = run_podman("inspect", f"localhost/{app_name}:latest", "--format", "{{.Id}}").stdout.strip()
    state_file = app_cfg_dir / ".last_applied_state.json"
    orig_state = json.loads(state_file.read_text())
    orig_digest = orig_state.get("registry_digest")
    assert orig_digest, "Expected registry_digest to be recorded after install"

    # Inject legacy 0.5.5 artifacts: .needs_apply, legacy hash keys, legacy security.gpg_key_id
    (app_cfg_dir / ".needs_apply").touch()
    orig_state["security"] = "legacy-hash"
    orig_state["integration_critical"] = "legacy-hash"
    state_file.write_text(json.dumps(orig_state, indent=2))

    saved_cfg_path = app_cfg_dir / "config.yml"
    saved_cfg = yaml.safe_load(saved_cfg_path.read_text())
    saved_cfg["security"] = {"gpg_key_id": "0123456789ABCDEF"}
    saved_cfg_path.write_text(yaml.safe_dump(saved_cfg, sort_keys=False))

    # Recreate container manually with old 0.5.5 flags (no --init, default 2048 pids, 64m shm)
    run_podman("rm", "-f", app_name)
    run_podman(
        "create",
        "--name", app_name,
        "--label", "debox.managed=true",
        "--userns=keep-id",
        "--network=none",
        "-v", f"{app_home_dir}:{os.path.expanduser('~')}:Z",
        f"localhost/{app_name}:latest",
    )

    # Confirm pre-repair state exhibits the old 0.5.5 limits (PID 1 = python3, pids=2048, shm=64m)
    pre_probe = run_debox(
        "run", app_name, "--", "python3", "-c",
        "import pathlib, shutil; "
        "print('PID1=' + pathlib.Path('/proc/1/comm').read_text().strip()); "
        "print('PIDS=' + pathlib.Path('/sys/fs/cgroup/pids.max').read_text().strip()); "
        "print('SHM=' + str(shutil.disk_usage('/dev/shm').total // (1024*1024)))",
        check=False,
    )
    assert pre_probe.returncode == 0, pre_probe.stdout + pre_probe.stderr
    assert "PID1=python3" in pre_probe.stdout
    assert "PIDS=2048" in pre_probe.stdout
    pre_shm_line = [line for line in pre_probe.stdout.splitlines() if line.startswith("SHM=")][0]
    assert int(pre_shm_line.split("=")[1]) <= 64

    # `debox list` must handle legacy config/state cleanly
    list_res = run_debox("list", check=False)
    assert list_res.returncode == 0, list_res.stdout + list_res.stderr
    assert app_name in list_res.stdout

    # Now run `debox repair` (the exact host upgrade command)
    old_cid = run_podman("inspect", app_name, "--format", "{{.Id}}").stdout.strip()
    repair_res = run_debox("repair", app_name, check=False)
    assert repair_res.returncode == 0, repair_res.stdout + repair_res.stderr

    new_cid = run_podman("inspect", app_name, "--format", "{{.Id}}").stdout.strip()
    new_iid = run_podman("inspect", f"localhost/{app_name}:latest", "--format", "{{.Id}}").stdout.strip()
    assert new_cid != old_cid
    assert new_iid == orig_iid  # Image was NOT rebuilt

    # Verify container now has 0.6.0 runtime improvements
    post_probe = run_debox(
        "run", app_name, "--", "python3", "-c",
        "import pathlib, shutil; "
        "print('PID1=' + pathlib.Path('/proc/1/comm').read_text().strip()); "
        "print('PIDS=' + pathlib.Path('/sys/fs/cgroup/pids.max').read_text().strip()); "
        "print('SHM=' + str(shutil.disk_usage('/dev/shm').total // (1024*1024)))",
        check=False,
    )
    assert post_probe.returncode == 0, post_probe.stdout + post_probe.stderr
    assert any(f"PID1={name}" in post_probe.stdout for name in ("podman-init", "catatonit", "tini"))
    assert "PIDS=16384" in post_probe.stdout
    assert "SHM=1024" in post_probe.stdout

    # Verify isolated home data and registry_digest were both preserved
    assert marker.read_text() == "user-state-intact"
    new_state = json.loads(state_file.read_text())
    assert new_state.get("registry_digest") == orig_digest
    assert "security" not in new_state
    assert "integration_critical" not in new_state


def test_concurrency_and_shm_stress(test_base_image, app_factory):
    """
    Verifies the container genuinely exceeds the old 2048 PID/thread limit and 64MB /dev/shm limit
    while reaping a burst of 50 orphaned grandchildren with 0 zombies left behind.
    """
    app_name = "debox-itest-stress"
    cfg_path = app_factory(app_name, _minimal_app_config(app_name, test_base_image))

    res = run_debox("install", "--config", str(cfg_path), check=False)
    assert res.returncode == 0, res.stdout + res.stderr

    stress_script = """
import os, pathlib, threading, time

# 1. Exceed old 2048 thread limit (spawn 2200 concurrent threads)
threading.stack_size(128 * 1024)
barrier = threading.Event()
started = 0
lock = threading.Lock()

def worker():
    global started
    with lock:
        started += 1
    barrier.wait()

threads = [threading.Thread(target=worker) for _ in range(2200)]
for t in threads:
    t.start()
while started < 2200:
    time.sleep(0.02)
barrier.set()
for t in threads:
    t.join()
print(f"THREADS_OK={started}")

# 2. Exceed old 64 MB /dev/shm cap (write 128 MB file to /dev/shm)
shm_file = pathlib.Path("/dev/shm/debox_stress_test.bin")
chunk = b"x" * (1024 * 1024)
try:
    with shm_file.open("wb") as f:
        for _ in range(128):
            f.write(chunk)
    written_mb = shm_file.stat().st_size // (1024 * 1024)
    print(f"SHM_WRITE_MB={written_mb}")
finally:
    shm_file.unlink(missing_ok=True)

# 3. Burst of 50 orphaned grandchildren -> 0 zombies
for _ in range(50):
    p = os.fork()
    if p == 0:
        g = os.fork()
        if g == 0:
            os._exit(0)
        os._exit(0)
    os.waitpid(p, 0)
time.sleep(0.5)
zombies = []
for proc in pathlib.Path("/proc").iterdir():
    if proc.name.isdigit():
        try:
            if (proc / "stat").read_text().rsplit(")", 1)[1].split()[0] == "Z":
                zombies.append(proc.name)
        except FileNotFoundError:
            pass
print(f"ZOMBIES={len(zombies)}")
"""
    stress_res = run_debox("run", app_name, "--", "python3", "-c", stress_script, check=False)
    assert stress_res.returncode == 0, stress_res.stdout + stress_res.stderr
    assert "THREADS_OK=2200" in stress_res.stdout
    assert "SHM_WRITE_MB=128" in stress_res.stdout
    assert "ZOMBIES=0" in stress_res.stdout


def test_desktop_integration_local_deb_and_aliases(test_base_image, app_factory, shared_tmp_dir):
    """
    Tests image.local_debs + full desktop_integration: true (.desktop export, Name suffix,
    StartupWMClass, skip_names, skip_categories, SVG icon export, alias creation, repair, and removal).
    """
    # Build a tiny synthetic .deb package (~1 KB)
    pkg_dir = shared_tmp_dir / "fake-gui-pkg"
    (pkg_dir / "DEBIAN").mkdir(parents=True)
    (pkg_dir / "usr" / "local" / "bin").mkdir(parents=True)
    (pkg_dir / "usr" / "share" / "applications").mkdir(parents=True)
    (pkg_dir / "usr" / "share" / "icons" / "hicolor" / "scalable" / "apps").mkdir(parents=True)

    (pkg_dir / "DEBIAN" / "control").write_text(
        "Package: itest-fake-gui\n"
        "Version: 1.0.0\n"
        "Architecture: all\n"
        "Maintainer: Test <test@example.com>\n"
        "Description: Synthetic GUI package for debox integration tests\n"
    )
    bin_file = pkg_dir / "usr" / "local" / "bin" / "itest-gui"
    bin_file.write_text("#!/bin/sh\necho fake-gui-ran \"$@\"\n")
    os.chmod(bin_file, 0o755)

    (pkg_dir / "usr" / "share" / "applications" / "itest-gui.desktop").write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=ITest GUI\n"
        "Exec=/usr/local/bin/itest-gui %F\n"
        "Icon=itest-gui\n"
        "Categories=Development;\n"
    )
    (pkg_dir / "usr" / "share" / "applications" / "itest-skip-me.desktop").write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Skip By Name\n"
        "Exec=/usr/local/bin/itest-gui\n"
        "Categories=Development;\n"
    )
    (pkg_dir / "usr" / "share" / "applications" / "itest-skip-cat.desktop").write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Skip By Category\n"
        "Exec=/usr/local/bin/itest-gui\n"
        "Categories=System;\n"
    )
    (pkg_dir / "usr" / "share" / "icons" / "hicolor" / "scalable" / "apps" / "itest-gui.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64"><rect width="64" height="64"/></svg>\n'
    )

    deb_path = shared_tmp_dir / "itest-fake-gui_1.0.0_all.deb"
    subprocess.run(["dpkg-deb", "--root-owner-group", "--build", str(pkg_dir), str(deb_path)], check=True)

    app_name = "debox-itest-desktop"
    cfg = _minimal_app_config(
        app_name,
        test_base_image,
        image={
            "base": test_base_image,
            "packages": [],
            "local_debs": [str(deb_path)],
        },
        runtime={"default_exec": "itest-gui"},
        integration={
            "desktop_integration": True,
            "startup_wm_class": "itest-wm-class",
            "aliases": {"itest-gui": "itest-gui-alias"},
            "skip_names": ["itest-skip-me.desktop"],
            "skip_categories": ["System"],
        },
    )
    cfg_path = app_factory(app_name, cfg)

    install_res = run_debox("install", "--config", str(cfg_path), check=False)
    assert install_res.returncode == 0, install_res.stdout + install_res.stderr

    _, data_home, bin_dir = get_itest_xdg_dirs()
    desktop_file = data_home / "applications" / f"{app_name}_itest-gui.desktop"
    skipped_name_file = data_home / "applications" / f"{app_name}_itest-skip-me.desktop"
    skipped_cat_file = data_home / "applications" / f"{app_name}_itest-skip-cat.desktop"
    icon_file = data_home / "icons" / "hicolor" / "scalable" / "apps" / f"{app_name}_itest-gui.svg"
    alias_file = bin_dir / "itest-gui-alias"

    assert desktop_file.is_file()
    assert not skipped_name_file.exists()
    assert not skipped_cat_file.exists()
    assert icon_file.is_file()
    assert alias_file.is_file()
    assert os.access(alias_file, os.X_OK)

    desktop_text = desktop_file.read_text()
    assert f"Name=ITest GUI ({app_name})" in desktop_text
    assert "StartupWMClass=itest-wm-class" in desktop_text
    assert f"Icon={app_name}_itest-gui" in desktop_text
    assert f"Exec={alias_file} %F" in desktop_text

    # Repair must cleanly remove and re-export desktop integration
    repair_res = run_debox("repair", app_name, check=False)
    assert repair_res.returncode == 0, repair_res.stdout + repair_res.stderr
    assert desktop_file.is_file()
    assert icon_file.is_file()
    assert alias_file.is_file()

    # Remove --purge must clean up desktop file, icon, and alias
    rm_res = run_debox("remove", app_name, "--purge", check=False)
    assert rm_res.returncode == 0, rm_res.stdout + rm_res.stderr
    assert not desktop_file.exists()
    assert not icon_file.exists()
    assert not alias_file.exists()


def test_install_idempotency_and_cli_error_edges(test_base_image, app_factory):
    app_name = "debox-itest-edges"
    cfg = _minimal_app_config(app_name, test_base_image, runtime={"default_exec": "sh -c 'echo v1'"})
    cfg_path = app_factory(app_name, cfg)

    # 1. Fresh install
    assert run_debox("install", "--config", str(cfg_path), check=False).returncode == 0

    # 2. Re-installing identical config is idempotent (exit 0)
    dup_res = run_debox("install", "--config", str(cfg_path), check=False)
    assert dup_res.returncode == 0
    assert "already installed" in dup_res.stdout

    # 3. Re-installing by name alone when already installed is idempotent (exit 0)
    by_name_res = run_debox("install", app_name, check=False)
    assert by_name_res.returncode == 0
    assert "already installed" in by_name_res.stdout

    # 4. Installing different config on already-installed app fails & recommends reinstall
    diff_cfg = _minimal_app_config(app_name, test_base_image, runtime={"default_exec": "sh -c 'echo v2'"})
    diff_cfg_path = app_factory(app_name, diff_cfg)
    diff_res = run_debox("install", "--config", str(diff_cfg_path), check=False)
    assert diff_res.returncode != 0
    assert f"debox reinstall {app_name} --config" in diff_res.stdout

    # 5. Name mismatch fails
    mismatch_res = run_debox("install", "wrong-container-name", "--config", str(cfg_path), check=False)
    assert mismatch_res.returncode != 0
    assert "Name mismatch" in mismatch_res.stdout

    # 6. Non-purge remove followed by `debox install <name>` reinstalls from saved config
    assert run_debox("remove", app_name, check=False).returncode == 0
    re_res = run_debox("install", app_name, check=False)
    assert re_res.returncode == 0, re_res.stdout + re_res.stderr

    # 7. Non-existent container error handling
    assert run_debox("repair", "debox-itest-does-not-exist", check=False).returncode != 0
    assert run_debox("remove", "debox-itest-does-not-exist", check=False).returncode == 0


def test_run_exit_code_prepend_args_and_container_stops(test_base_image, app_factory):
    app_name = "debox-itest-run-edges"
    cfg = _minimal_app_config(
        app_name,
        test_base_image,
        runtime={
            "default_exec": "echo",
            "prepend_exec_args": ["--prepended"],
        },
    )
    cfg_path = app_factory(app_name, cfg)
    assert run_debox("install", "--config", str(cfg_path), check=False).returncode == 0

    # Verify prepend_exec_args are inserted before CLI arguments
    res_prepend = run_debox("run", app_name, "--", "echo", "arg1", "arg with spaces", check=False)
    assert res_prepend.returncode == 0
    assert "--prepended arg1 arg with spaces" in res_prepend.stdout

    # Verify non-zero exit code is propagated AND container is stopped afterwards
    # (Use config without prepend_exec_args so `sh -c` receives clean flags)
    cfg_no_prepend = _minimal_app_config(app_name, test_base_image, runtime={"default_exec": "sh -c 'exit 42'"})
    cfg_path2 = app_factory(app_name, cfg_no_prepend)
    assert run_debox("reinstall", app_name, "--config", str(cfg_path2), check=False).returncode == 0

    exit_res = run_debox("run", app_name, check=False)
    assert exit_res.returncode == 42

    state = run_podman("inspect", app_name, "--format", "{{.State.Status}}").stdout.strip()
    assert state == "exited"


def test_upgrade_in_place(test_base_image, app_factory):
    app_name = "debox-itest-upgrade-apt"
    cfg = _minimal_app_config(
        app_name,
        test_base_image,
        permissions={"network": True, "gpu": False, "sound": False, "system_dbus": False},
    )
    cfg_path = app_factory(app_name, cfg)
    assert run_debox("install", "--config", str(cfg_path), check=False).returncode == 0

    upg_res = run_debox("upgrade", app_name, check=False)
    assert upg_res.returncode == 0, upg_res.stdout + upg_res.stderr

    # Container should be stopped after upgrade
    state = run_podman("inspect", app_name, "--format", "{{.State.Status}}").stdout.strip()
    assert state == "exited"


def test_deb_package_installs_cleanly_on_debian_trixie(ensure_podman):
    """
    Verifies the built .deb package installs cleanly on Debian Trixie:
    - All declared Depends packages exist in Debian Trixie repositories
    - Package unpacks cleanly with root:root ownership
    - /usr/bin/debox runs under system Python with zero import errors
    - Removed commands (apply, configure, network) are absent
    - Both man pages (debox.1 and debox.yml.5) and /etc/profile.d/debox.sh are valid
    """
    deb_files = sorted(REPO_ROOT.glob("debox_*_all.deb"))
    assert deb_files, "Build the .deb package first with `make build`"
    deb_file = deb_files[-1]

    verify_script = f"""
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq

# 1. Verify every declared dependency exists in Debian Trixie repos
DEPENDS=$(dpkg-deb -f /pkg/{deb_file.name} Depends | tr ',' '\\n' | sed 's/^ *//;s/ *$//')
for dep in $DEPENDS; do
    apt-cache show "$dep" >/dev/null
    echo "DEP_OK=$dep"
done

# 2. Install Python runtime deps + man-db (skip heavy podman binary in throwaway container)
apt-get install -y -qq --no-install-recommends \\
    python3 python3-typer python3-rich python3-yaml python3-requests python3-pil man-db

# 3. Remove slim image's man-page exclusion so dpkg installs man pages as on a real host
rm -f /etc/dpkg/dpkg.cfg.d/docker /etc/dpkg/dpkg.cfg.d/excludes
dpkg --ignore-depends=podman -i /pkg/{deb_file.name}

# 4. Verify installed entrypoint runs cleanly under system Python
HELP_OUT=$(/usr/bin/debox --help)
echo "$HELP_OUT" | grep -q "install"
echo "$HELP_OUT" | grep -q "repair"
echo "$HELP_OUT" | grep -q "reinstall"
! /usr/bin/debox apply foo >/dev/null 2>&1
! /usr/bin/debox configure foo >/dev/null 2>&1
! /usr/bin/debox network allow foo >/dev/null 2>&1

# 5. Verify profile script syntax and man pages
sh -n /etc/profile.d/debox.sh
man -P cat 1 debox | grep -q "debox"
man -P cat 5 debox.yml | grep -q "pids_limit"
man -P cat 5 debox.yml | grep -q "shm_size"

echo "DEB_TRIXIE_INSTALL_OK"
"""
    res = run_podman(
        "run", "--rm",
        "-v", f"{REPO_ROOT}:/pkg:ro",
        "docker.io/library/debian:trixie-slim",
        "bash", "-c", verify_script,
        check=False,
    )
    assert res.returncode == 0, f"Trixie .deb install verification failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
    assert "DEB_TRIXIE_INSTALL_OK" in res.stdout
