# Change Request: Container Concurrency Improvements, Modernization & Cleanup

- **Status:** Approved
- **Target Project:** Debox
- **Date:** 2026-12-21

## 1. Context & Motivation

Debox is entering maintenance mode ahead of a planned successor, but it will still be used for several active projects (including the successor itself and a .NET 11 + Microsoft Playwright UI test framework). Currently, running parallel Playwright test workers inside a Debox container hits two hard bottlenecks:

1. **Accumulating zombie processes:** `keep_alive.py` runs as PID 1 inside every container and does not reap orphaned child processes (`SIGCHLD`). Over multiple test sessions, hundreds to over a thousand `<defunct>` processes accumulate and remain counted against the container's process budget.
2. **Low process/thread ceiling:** Podman's default `pids_limit` is `2048` (counting both processes and OS threads). Combined with VS Code and Playwright/.NET thread pools, this caps parallel test execution at ~2 workers on a 20-core workstation.
3. **Shared memory pressure (`/dev/shm`):** Podman defaults `/dev/shm` to `64 MB`. An Electron/VS Code session alone consumes ~29 MB (~46%), leaving minimal headroom for 4–8 concurrent Playwright Chromium instances.

In addition, Debox carries legacy commands (`configure`, `apply`, `network`), GPG-based commit signing support, and `.secrets`/PAT-based push/release scripts that have been superseded by simpler workflows (editing YAML + `reinstall`, SSH-based Git auth/signing, and GitHub Actions).

## 2. Goals

- Enable reliable, high-concurrency workloads (4–8+ parallel Playwright/.NET test workers) inside Debox containers without zombie accumulation or hitting low cgroup limits.
- Add a fast, lightweight automated test suite (unit + lightweight Podman integration tests) without relying on heavy GUI applications.
- Simplify the CLI and codebase by removing unused configuration-mutation commands and GPG commit signing.
- Modernize repository operations and releases: switch to SSH remote, remove `.secrets`/PAT scripts, and automate GitHub Releases via GitHub Actions while preserving local `.deb` builds.

## 3. Scope of Changes

### 3.1 Container Runtime Improvements
- **Init process (`--init`):** Always pass `--init` to `podman create` so Podman's `catatonit` runs as PID 1, reaps orphaned/zombie processes automatically, and forwards signals (`SIGTERM`/`SIGINT`) cleanly to `keep_alive.py`.
- **PID limit (`--pids-limit`):**
  - Increase default container PID limit from Podman's `2048` to **`16384`**.
  - Add optional `runtime.pids_limit` configuration key in `debox.yml` accepting any positive integer or `-1` (unlimited, bounded by host user/kernel limits).
- **Shared memory size (`--shm-size`):**
  - Increase default container `/dev/shm` cap from Podman's `64m` to **`1g`** (dynamically allocated in RAM; prevents Chromium `/dev/shm` exhaustion under parallel Playwright runs).
  - Add optional `runtime.shm_size` configuration key in `debox.yml` accepting standard Podman size strings (e.g., `"512m"`, `"1g"`, `"2g"`).

### 3.2 CLI & Codebase Cleanup
- **Remove commands:** `debox apply`, `debox configure`, and `debox network` (`allow`/`deny`).
- **Remove dead supporting code:**
  - Command modules: `apply_cmd.py`, `configure_cmd.py`, `network_cmd.py`.
  - Autocompletion helpers for config keys/booleans in `autocompletion.py`.
  - Config mutation helpers (`save_config`, `_convert_type`, `update_config_value`) in `config_utils.py`.
  - `.needs_apply` flag logic and `integration_critical` hash splitting in `hash_utils.py`.
  - Obsolete `"Config Status"` column in `list_cmd.py`.
  - Unused `temp_log_level()` in `log_utils.py`.
- **Update user guidance:** Update `install_cmd.py` mismatch error message to recommend `debox reinstall <container> --config <file>` (fixing the existing unformatted `{final_container_name}` string).
- **Retain** `permissions.network` in `debox.yml` (only the `debox network` CLI subcommand is removed).

### 3.3 Remove GPG Commit Signing in Favor of SSH
- **Remove GPG container isolation:**
  - Delete `debox/core/gpg_utils.py`.
  - Remove `security.gpg_key_id` handling, `~/.gnupg` mounting, `DEBOX_GPG_KEY_ID` injection, `DEBOX_SECURITY_DIR`, and `security` hash tracking across `container_ops.py`, `install_cmd.py`, `remove_cmd.py`, `repair_cmd.py`, `config_utils.py`, and `hash_utils.py`.
  - **Retain** `gpg` installation and `gpg --dearmor` in `_generate_containerfile()` for external APT repository keys.
- **Document SSH pattern (Option A):** Update `README.md`, `docs/debox.yml.5.md`, and `examples/vscode-debox.yml` to document SSH agent forwarding + public key mounting + `post_install` Git SSH signing configuration.
- **Remove GPG package signing:** Remove the broken `gpg --armor --detach-sign` step and `.asc` handling from `scripts/build_deb.sh` and `Makefile`. (`git tag -s` continues to work automatically via Git's `gpg.format=ssh`.)

### 3.4 Lightweight Test Suite
- **Delete obsolete Firefox / removed-command tests:** Remove `test_advanced_config.sh`, `test_config_changes.sh`, `test_tier1_rebuild.sh`, `test_tier2_recreation.sh`, and `test_tier3_integration.sh`.
- **Introduce `pytest` test suite:**
  - **Unit tests (`tests/unit/`):** Fast (<1s), no Podman required. Cover Podman flag generation (`--init`, `--pids-limit`, optional `--shm-size`, no GPG flags), Containerfile generation, config loading, and CLI command registration.
  - **Lightweight integration tests (`tests/integration/`, marked `@pytest.mark.integration`):** Built once per session on `debian:stable-slim` (`packages: []`) with tiny/zero app packages and isolated `debox-itest-*` names with automatic teardown. Verify:
    - Zombie process reaping & PID 1 = `catatonit`.
    - Default and custom `/sys/fs/cgroup/pids.max` and `/dev/shm` size (`1g` default and custom `runtime.shm_size`).
    - Core app lifecycle (`install`, `list`, `run`, `repair`, `reinstall` preserving home dir, `remove`, `remove --purge`).
    - Registry lifecycle & edge cases (porting scenarios from `test_registry_lifecycle.sh` and `test_registry_edge_cases.sh`).

### 3.5 Packaging, Scripts & GitHub Actions Release Pipeline
- **Delete `.secrets`/PAT scripts:** Remove `scripts/push_repo.sh` and `scripts/release_github.sh`.
- **Switch local Git remote:** Update `origin` from HTTPS to `git@github.com:marcinkaim/debox.git`.
- **Refactor `scripts/build_deb.sh`:** Make it a pure, deterministic `.deb` builder usable identically locally and in CI (remove `auto_bump_version()` side effects, remove GPG signing, derive maintainer from `debian/changelog` with fallback to Git config, generate `SHA256SUMS`).
- **Keep & fix `scripts/bump_version.sh`:** Explicit version-bump script (`major|minor|patch|rel`) that updates `debian/changelog` and `README.md`, commits, and creates an SSH-signed tag `v<version>`.
- **Simplify `Makefile`:** Keep `build`, `install`, `bump`, `test`, `test-integration`, `clean`; remove `push`, `release`, `publish`.
- **Add GitHub Actions workflows:**
  - `.github/workflows/ci.yml`: Run unit tests and verify `.deb` build inside `debian:trixie` on push/PR.
  - `.github/workflows/release.yml`: Trigger on tag push `v*`; validate tag matches `debian/changelog`, build `.deb` + `SHA256SUMS` inside `debian:trixie`, and publish a GitHub Release using built-in `GITHUB_TOKEN` (no PATs or `.secrets`).

## 4. Out of Scope
- Adding automated SSH agent mounting flags (`permissions.ssh_agent`) — deferred in favor of explicit YAML mounts (Option A).
- Major architectural rewrites (deferred to Debox's successor).
- Running full Podman integration tests inside GitHub Actions runners (CI runs unit tests + `.deb` packaging verification; integration tests run locally against rootless Podman).

## 5. Acceptance Criteria
1. Newly created or repaired containers run `catatonit` as PID 1, reap orphaned child processes (0 zombies remaining), report `16384` (or the configured `runtime.pids_limit`) in `/sys/fs/cgroup/pids.max`, and have `/dev/shm` sized to `1g` (or the configured `runtime.shm_size`).
2. `debox --help` no longer exposes `apply`, `configure`, or `network`; no GPG commit-signing code remains.
3. Unit tests pass in < 2 seconds without Podman; lightweight integration tests pass end-to-end and leave zero residual test containers, images, or configs.
4. `make build` (and `./scripts/build_deb.sh`) produces a valid `debox_<version>_all.deb` locally without mutating Git state or requiring GPG/PAT credentials.
5. GitHub Actions CI and Release workflows validate cleanly and require zero custom secrets.
6. Local `origin` remote points to `git@github.com:marcinkaim/debox.git`.

## 6. Migration Notes for Existing Containers
- Existing containers (e.g., `debox-ui-tests-framework`, `debox-vscode-debox`) do **not** require rebuilding images to gain `--init`, `--pids-limit 16384`, and `--shm-size 1g`; running `debox repair <container_name>` after installing the new `.deb` recreates the container instance with the new flags while keeping the existing image and home directory intact.
- Existing `config.yml` files that do not specify `runtime.pids_limit` or `runtime.shm_size` automatically receive the new `16384` and `1g` defaults.
