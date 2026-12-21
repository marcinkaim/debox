# tests/unit/test_container_ops.py

from pathlib import Path
import pytest

from debox.core import config_utils, container_ops, global_config, hash_utils


def _minimal_config(**overrides):
    cfg = {
        "version": 1,
        "app_name": "Test App",
        "container_name": "debox-test-app",
        "image": {
            "base": "debian:stable-slim",
            "packages": [],
        },
        "runtime": {
            "default_exec": "true",
        },
        "integration": {
            "desktop_integration": False,
        },
        "permissions": {
            "network": True,
            "system_dbus": False,
        },
    }
    cfg.update(overrides)
    return cfg


def _get_flag_value(flags: list[str], flag_name: str):
    idx = flags.index(flag_name)
    return flags[idx + 1]


class TestGeneratePodmanFlags:
    def test_includes_init_and_default_limits(self):
        flags = container_ops._generate_podman_flags(_minimal_config())

        assert "--init" in flags
        assert _get_flag_value(flags, "--pids-limit") == str(container_ops.DEFAULT_PIDS_LIMIT)
        assert _get_flag_value(flags, "--shm-size") == container_ops.DEFAULT_SHM_SIZE
        assert "--userns=keep-id" in flags

    def test_custom_pids_limit_and_shm_size(self):
        cfg = _minimal_config(
            runtime={
                "default_exec": "true",
                "pids_limit": 8192,
                "shm_size": "2g",
            }
        )
        flags = container_ops._generate_podman_flags(cfg)

        assert _get_flag_value(flags, "--pids-limit") == "8192"
        assert _get_flag_value(flags, "--shm-size") == "2g"

    def test_unlimited_pids_limit(self):
        cfg = _minimal_config(runtime={"default_exec": "true", "pids_limit": -1})
        flags = container_ops._generate_podman_flags(cfg)

        assert _get_flag_value(flags, "--pids-limit") == "-1"

    @pytest.mark.parametrize("bad_value", [0, -5, True, False, "8192", None])
    def test_invalid_pids_limit_falls_back_to_default(self, bad_value):
        cfg = _minimal_config(runtime={"default_exec": "true", "pids_limit": bad_value})
        flags = container_ops._generate_podman_flags(cfg)

        assert _get_flag_value(flags, "--pids-limit") == str(container_ops.DEFAULT_PIDS_LIMIT)

    @pytest.mark.parametrize("bad_value", ["", "   ", 1024, None, True])
    def test_invalid_shm_size_falls_back_to_default(self, bad_value):
        cfg = _minimal_config(runtime={"default_exec": "true", "shm_size": bad_value})
        flags = container_ops._generate_podman_flags(cfg)

        assert _get_flag_value(flags, "--shm-size") == container_ops.DEFAULT_SHM_SIZE

    def test_network_permission_flags(self):
        flags_enabled = container_ops._generate_podman_flags(_minimal_config())
        assert "--network=default" in flags_enabled

        cfg_disabled = _minimal_config(permissions={"network": False, "system_dbus": False})
        flags_disabled = container_ops._generate_podman_flags(cfg_disabled)
        assert "--network=none" in flags_disabled

    def test_environment_and_volumes(self):
        cfg = _minimal_config(
            runtime={
                "default_exec": "true",
                "environment": {"FOO": "bar", "SSH_AUTH_SOCK": "/run/user/1000/keyring/ssh"},
            },
            storage={
                "volumes": [
                    "/tmp/a:/mnt/a",
                    "/tmp/b:/mnt/b:ro",
                ]
            },
        )
        flags = container_ops._generate_podman_flags(cfg)

        assert "FOO=bar" in flags
        assert "SSH_AUTH_SOCK=/run/user/1000/keyring/ssh" in flags
        assert "/tmp/a:/mnt/a:Z" in flags
        assert "/tmp/b:/mnt/b:ro" in flags

    def test_legacy_security_gpg_key_is_ignored(self):
        cfg = _minimal_config(security={"gpg_key_id": "0123456789ABCDEF"})
        flags = container_ops._generate_podman_flags(cfg)

        assert not any("DEBOX_GPG_KEY_ID" in f for f in flags)
        assert not any(".gnupg" in f for f in flags)


class TestGenerateContainerfile:
    def test_standard_debian_base_generates_setup_and_keep_alive(self):
        cfg = _minimal_config(
            image={
                "base": "debian:stable-slim",
                "packages": ["bc"],
                "repositories": [
                    {
                        "repo_string": "deb https://example.com/apt stable main",
                        "key_url": "https://example.com/key.asc",
                        "key_path": "/usr/share/keyrings/example.gpg",
                        "list_filename": "example.list",
                    }
                ],
            }
        )
        content = container_ops._generate_containerfile(cfg, "testuser", 1000, "C.UTF-8")

        assert "FROM debian:stable-slim" in content
        assert "gpg --dearmor > /usr/share/keyrings/example.gpg" in content
        assert "apt-get install -y bc" in content
        assert 'CMD ["/usr/local/bin/keep_alive.py"]' in content

    def test_debox_base_skips_bootstrap_packages(self):
        cfg = _minimal_config(
            image={
                "base": "localhost/debox-base-minimal:latest",
                "packages": [],
            }
        )
        content = container_ops._generate_containerfile(cfg, "testuser", 1000, "C.UTF-8")

        assert "FROM localhost/debox-base-minimal:latest" in content
        assert "locale-gen" not in content
        assert "useradd" not in content
        assert 'CMD ["/usr/local/bin/keep_alive.py"]' in content

    def test_host_opener_does_not_mutate_config_packages(self):
        packages = ["bc"]
        cfg = _minimal_config(
            image={"base": "localhost/debox-base:latest", "packages": packages},
            integration={"desktop_integration": True},
            permissions={"host_opener": True},
        )
        content = container_ops._generate_containerfile(cfg, "testuser", 1000, "C.UTF-8")

        assert "xdg-utils" in content
        assert packages == ["bc"]


class TestConfigAndHashes:
    def test_load_config_valid_and_missing_keys(self, tmp_path: Path):
        valid_file = tmp_path / "valid.yml"
        valid_file.write_text(
            "version: 1\napp_name: Demo\ncontainer_name: debox-demo\nimage:\n  base: debian:stable-slim\n"
        )
        loaded = config_utils.load_config(valid_file)
        assert loaded["container_name"] == "debox-demo"

        invalid_file = tmp_path / "invalid.yml"
        invalid_file.write_text("version: 1\napp_name: Demo\n")
        with pytest.raises(ValueError, match="container_name"):
            config_utils.load_config(invalid_file)

    def test_calculate_hashes_excludes_security_and_critical_split(self):
        cfg1 = _minimal_config()
        cfg2 = _minimal_config(security={"gpg_key_id": "ABC123"})

        h1 = hash_utils.calculate_hashes(cfg1)
        h2 = hash_utils.calculate_hashes(cfg2)

        assert set(h1.keys()) == {"image", "storage", "runtime", "integration", "permissions"}
        assert "security" not in h1
        assert "integration_critical" not in h1
        assert h1 == h2

    def test_registry_api_address_uses_host_containers_internal_inside_container(self, monkeypatch):
        monkeypatch.setattr(global_config, "is_running_in_container", lambda: True)
        assert global_config.get_registry_address() == "localhost:5000"
        assert global_config.get_registry_api_address() == "host.containers.internal:5000"

        monkeypatch.setattr(global_config, "is_running_in_container", lambda: False)
        assert global_config.get_registry_api_address() == "localhost:5000"
