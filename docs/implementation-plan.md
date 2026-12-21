# Implementation Plan: Debox Concurrency, Modernization & Cleanup

- **Reference:** [change-request.md](change-request.md)
- **Status:** Approved
- **Date:** 2026-12-21

---

## Phase 1: Container Runtime Improvements (`--init`, `--pids-limit`, `--shm-size`)

### Files to Modify
1. **`debox/core/container_ops.py`**
   - Define `DEFAULT_PIDS_LIMIT = 16384` and `DEFAULT_SHM_SIZE = "1g"`.
   - In `_generate_podman_flags(config)`:
     - Append `"--init"` unconditionally so Podman mounts `catatonit` as PID 1.
     - Read `pids_limit = runtime_cfg.get("pids_limit", DEFAULT_PIDS_LIMIT)`. Validate it is an integer (`>= 1` or `-1`; log a warning and fall back to default on invalid values) and extend flags with `["--pids-limit", str(pids_limit)]`.
     - Read `shm_size = runtime_cfg.get("shm_size", DEFAULT_SHM_SIZE)`. Validate it is a non-empty string (falling back to default on invalid values) and extend flags with `["--shm-size", str(shm_size)]`.
2. **`docs/debox.yml.5.md` & `README.md`**
   - Document `runtime.pids_limit` (default `16384`, `-1` for unlimited) and `runtime.shm_size` (default `"1g"`).

### Verification
- Unit tests assert `--init`, `--pids-limit 16384`, and `--shm-size 1g` (plus custom/unlimited overrides) appear in generated Podman flags.
- Integration test verifies PID 1 is `catatonit`, orphaned children are reaped (0 zombies), `/sys/fs/cgroup/pids.max` matches expected values, and `/dev/shm` reflects the configured size.

---

## Phase 2: Remove Obsolete Commands (`apply`, `configure`, `network`)

### Files to Delete
- `debox/commands/apply_cmd.py`
- `debox/commands/configure_cmd.py`
- `debox/commands/network_cmd.py`

### Files to Modify
1. **`debox/cli.py`**
   - Remove imports for `apply_cmd`, `configure_cmd`, `network_cmd`, and autocompletion constants/functions used only by `configure`.
   - Remove `configure`, `apply`, and `network_app` (`network allow`, `network deny`).
2. **`debox/core/autocompletion.py`**
   - Keep only `complete_container_names()`; remove `VALID_CONFIG_KEYS`, `BOOLEAN_KEYS`, `LIST_KEYS`, `MAP_KEYS`, `complete_config_keys()`, `complete_boolean_values()`.
3. **`debox/core/config_utils.py`**
   - Remove `save_config()`, `_convert_type()`, and `update_config_value()`.
4. **`debox/core/hash_utils.py`**
   - Remove `FLAG_FILE_NAME`, `create_needs_apply_flag()`, `remove_needs_apply_flag()`, and the `integration_critical` hash split in `calculate_hashes()`.
5. **`debox/commands/install_cmd.py` & `debox/commands/repair_cmd.py`**
   - Remove calls to `hash_utils.remove_needs_apply_flag(...)`.
   - In `install_cmd.py`, update config-mismatch error message to recommend `debox reinstall {final_container_name} --config {config_path}`.
6. **`debox/commands/list_cmd.py`**
   - Remove the `"Config Status"` column and `.needs_apply` file check.
7. **`debox/core/log_utils.py`**
   - Remove unused `temp_log_level()`.

### Verification
- `grep` across `debox/` confirms zero remaining references to `apply_cmd`, `configure_cmd`, `network_cmd`, `.needs_apply`, or `update_config_value`.
- CLI unit tests confirm `debox --help` lists only the remaining supported commands.

---

## Phase 3: Remove GPG Commit Signing & Update Docs for SSH Signing

### Files to Delete
- `debox/core/gpg_utils.py`

### Files to Modify
1. **`debox/core/container_ops.py`**
   - Remove `gpg_utils` import and the `# --- Security / GPG Section ---` block in `_generate_podman_flags()`.
   - Keep APT key `gpg --dearmor` logic in `_generate_containerfile()` untouched.
2. **`debox/commands/install_cmd.py`**
   - Remove `gpg_utils` import and `gpg_utils.setup_gpg_context(...)` call.
3. **`debox/commands/remove_cmd.py`**
   - Remove `gpg_utils` import and the `"Removing security contexts..."` step.
4. **`debox/commands/repair_cmd.py`**
   - Remove `gpg_utils` import and `remove_gpg_context`/`setup_gpg_context` calls.
5. **`debox/core/config_utils.py`**
   - Remove unused `DEBOX_SECURITY_DIR` constant.
6. **`debox/core/hash_utils.py`**
   - Remove `'security'` from `SECTIONS_TO_HASH` and `calculate_hashes()`.
7. **Documentation & Examples:**
   - Update `README.md`, `docs/debox.1.md`, `docs/debox.yml.5.md`, and `examples/vscode-debox.yml`:
     - Remove `configure`/`apply`/`network` and `security.gpg_key_id` sections.
     - Add an SSH commit signing & agent forwarding example (mounting public keys, `known_hosts`, `config`, and `$SSH_AUTH_SOCK` + `post_install` Git config).
     - Fix build instructions in `README.md` (`./scripts/build_deb.sh` / `make build`).

### Verification
- `grep` confirms no remaining `gpg_utils`, `gpg_key_id`, or `DEBOX_GPG_KEY_ID` references in code or docs.
- Unit tests verify no `.gnupg` mount or `DEBOX_GPG_KEY_ID` env var is generated even if an old config contains a `security` block.

---

## Phase 4: Build Scripts, Git Remote, Makefile & GitHub Actions

### Files to Delete
- `scripts/push_repo.sh`
- `scripts/release_github.sh`
- Old local artifacts (`debox_0.5.5-1_all.deb`, `debox_0.5.5-1_all.deb.asc`) if desired via `make clean`.

### Repository Configuration
- Run `git remote set-url origin git@github.com:marcinkaim/debox.git` and verify with `git remote -v`.

### Files to Modify
1. **`scripts/build_deb.sh`**
   - Remove `auto_bump_version()` and GPG signing (`*.asc`).
   - Extract `VERSION` via `dpkg-parsechangelog -S Version` and `MAINTAINER` via `dpkg-parsechangelog -S Maintainer` (falling back to `DEBFULLNAME`/`DEBEMAIL` or `git config`).
   - Keep man page generation (`pandoc`), `debox/` packaging, `/usr/bin/debox` wrapper, and `/etc/profile.d/debox.sh`.
   - Generate `SHA256SUMS` for the produced `.deb`.
   - Ensure script exits cleanly both locally and inside a fresh `debian:trixie` CI container.
2. **`scripts/bump_version.sh`**
   - Fix the `rel` case so it also updates `README.md`, commits `debian/changelog`, and creates the SSH-signed tag `v<new_ver>`.
   - Verify `git tag -s` works cleanly with `gpg.format=ssh`.
3. **`Makefile`**
   - Keep targets: `all` (`build`), `build`, `install`, `bump`, `test`, `test-integration`, `clean`.
   - Remove `push`, `release`, `publish`.
   - Update `clean` to remove `build/`, `*.deb`, `*.asc`, `SHA256SUMS`.
4. **`.gitignore`**
   - Add `SHA256SUMS` (keep `.secrets` ignored defensively).

### Files to Create
1. **`.github/workflows/ci.yml`**
   - Trigger: `push` (to `main`) and `pull_request`.
   - Container: `debian:trixie`.
   - Steps:
     1. `actions/checkout@v4`
     2. Install dependencies (`python3`, `python3-pytest`, `python3-typer`, `python3-rich`, `python3-yaml`, `python3-requests`, `python3-pil`, `dpkg-dev`, `pandoc`).
     3. Run unit tests: `pytest -m "not integration"`.
     4. Build `.deb`: `./scripts/build_deb.sh` and inspect with `dpkg-deb --info` & `dpkg-deb --contents`.
2. **`.github/workflows/release.yml`**
   - Trigger: `push` tags matching `v*`.
   - Permissions: `contents: write`.
   - Container: `debian:trixie`.
   - Steps:
     1. `actions/checkout@v4`
     2. Validate tag (`${GITHUB_REF_NAME#v}`) matches `dpkg-parsechangelog -S Version`.
     3. Install build & test dependencies (`dpkg-dev`, `pandoc`, Python deps + `pytest`).
     4. Run unit tests (`pytest -m "not integration"`).
     5. Build package (`./scripts/build_deb.sh`) producing `debox_<version>_all.deb` and `SHA256SUMS`.
     6. Extract latest changelog entry for release notes.
     7. Create GitHub Release and upload `debox_<version>_all.deb` and `SHA256SUMS` using `softprops/action-gh-release@v2` with built-in `GITHUB_TOKEN`.

### Verification
- Run `make build` locally and inspect the resulting `.deb` with `dpkg-deb --info` and `dpkg-deb --contents`.
- Confirm `git status` remains clean after `make build` (no surprise commits/tags).
- Validate YAML syntax of both workflow files.

---

## Phase 5: Lightweight Test Suite (`pytest`)

### Files to Delete
- `tests/test_advanced_config.sh`
- `tests/test_config_changes.sh`
- `tests/test_tier1_rebuild.sh`
- `tests/test_tier2_recreation.sh`
- `tests/test_tier3_integration.sh`
- `tests/test_registry_lifecycle.sh` (superseded by pytest integration tests)
- `tests/test_registry_edge_cases.sh` (superseded by pytest integration tests)
- `tests/test-image.yml` (generated dynamically by pytest fixtures)

### Files to Create
1. **`pyproject.toml`** (update `[tool.pytest.ini_options]`)
   - Register the `integration` marker and set `testpaths = ["tests"]`.
2. **`tests/unit/test_container_ops.py`**
   - Test `_generate_podman_flags()`:
     - `--init` always present.
     - Default `--pids-limit 16384`, custom `runtime.pids_limit: 8192`, unlimited `runtime.pids_limit: -1`, invalid value fallback.
     - Default `--shm-size 1g`, custom `runtime.shm_size: 2g`, invalid value fallback.
     - `permissions.network: false` -> `--network=none`.
     - Environment variables and volume expansion.
     - Legacy `security.gpg_key_id` ignored (no `.gnupg` mount, no `DEBOX_GPG_KEY_ID`).
   - Test `_generate_containerfile()`:
     - Standard base vs `localhost/` debox base.
     - Packages, repositories (`gpg --dearmor` still works), `keep_alive.py` CMD.
3. **`tests/unit/test_cli.py`**
   - Use Typer `CliRunner` to verify removed commands (`apply`, `configure`, `network`) fail with usage error / are absent from `--help`, while core commands (`install`, `remove`, `reinstall`, `repair`, `list`, `run`, `upgrade`, `safe-prune`, `image`, `system`) are present.
4. **`tests/integration/conftest.py`**
   - Session-scoped fixture building a single minimal base image `debox-itest-base` from `debian:stable-slim` (`packages: []`) and cleaning it up on teardown.
   - Helper fixture for creating temporary `debox-itest-*` YAML configs and guaranteeing `debox remove <name> --purge` + Podman cleanup on teardown.
5. **`tests/integration/test_runtime_limits.py`** (`@pytest.mark.integration`)
   - **Zombie reaping test:** Launch container, spawn multiple short-lived orphaned grandchild processes via `python3`, wait briefly, inspect `/proc` inside the container, and assert PID 1 is `catatonit` and `0` zombie (`Z`) processes exist.
   - **PID limit test:** Assert `/sys/fs/cgroup/pids.max` equals `16384` by default, equals custom value (e.g., `4096`) when configured, and equals `max` when `runtime.pids_limit: -1`.
   - **SHM size test:** Assert `df -m /dev/shm` reflects the `1g` default and custom `runtime.shm_size` values.
6. **`tests/integration/test_app_lifecycle.py`** (`@pytest.mark.integration`)
   - End-to-end lightweight CLI app (`debox-itest-app` inheriting `localhost/debox-itest-base:latest`, installing a tiny package like `bc` or zero packages):
     - `install --config` -> `list` -> `run` (check stdout, exit code, env var, volume mount, `post_install` side effect).
     - `repair` -> assert container ID changes while image ID stays identical.
     - `reinstall --config` with updated env var -> assert isolated home file persists and new env var is active.
     - `remove` (home/config preserved) -> `remove --purge` (all artifacts removed).
7. **`tests/integration/test_registry.py`** (`@pytest.mark.integration`)
   - Port lightweight registry lifecycle & edge-case tests: `image build`, `image list`, local `podman rmi` + `image pull`, `image rm` (including missing digest fallback & ghost manifest handling), `image prune`, registry auto-start self-healing, and auto-restore on `debox run`.

### Verification
- Run `pytest -m "not integration"` -> all unit tests pass quickly.
- Run `pytest -m integration` -> all lightweight Podman integration tests pass and leave `debox list`, `podman ps -a`, and `podman images` clean of any `debox-itest-*` artifacts.
- Run `make build` -> verify `.deb` builds cleanly and passes `dpkg-deb --info`.

---

## Execution Order & Final Checklist
1. Implement Phases 1–3 (core Python changes + docs).
2. Implement Phase 4 (scripts, Makefile, Git remote, GitHub Actions).
3. Implement Phase 5 (pytest unit + lightweight integration tests).
4. Execute full verification: unit tests, integration tests, local `.deb` build, and `git diff` / `git status` review.
5. *(Post-install on host)* Install built `.deb` and run `debox repair debox-ui-tests-framework` to immediately apply `--init`, `--pids-limit 16384`, and `--shm-size 1g` without rebuilding the image.
