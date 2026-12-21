# Third-Party Notices

Debox is licensed under the [MIT License](LICENSE).

Debox relies on the following third-party open-source software components. None of these components are vendored or redistributed inside Debox source or binary packages; they are installed separately via Debian packages (`apt`), container images, or Python development environments.

## Runtime Python Dependencies

| Project | License | Upstream |
|---|---|---|
| **Typer** | MIT | https://github.com/fastapi/typer |
| **Rich** | MIT | https://github.com/Textualize/rich |
| **PyYAML** | MIT | https://github.com/yaml/pyyaml |
| **Requests** | Apache-2.0 | https://github.com/psf/requests |
| **Pillow** | MIT-CMU | https://github.com/python-pillow/Pillow |

## System & Container Runtime Dependencies

| Project | License | Upstream |
|---|---|---|
| **Podman** | Apache-2.0 | https://github.com/containers/podman |
| **crun** | GPL-2.0-or-later / LGPL-2.1-or-later | https://github.com/containers/crun |
| **catatonit** | GPL-3.0-or-later | https://github.com/openSUSE/catatonit |
| **Distribution Registry (`registry:2`)** | Apache-2.0 | https://github.com/distribution/distribution |

## Build & Test Dependencies

| Project | License | Upstream |
|---|---|---|
| **Pandoc** | GPL-2.0-or-later | https://pandoc.org |
| **pytest** | MIT | https://github.com/pytest-dev/pytest |
| **pytest-mock** | MIT | https://github.com/pytest-dev/pytest-mock |
