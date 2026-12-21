#!/bin/bash

set -e

# --- Configuration ---
APP_NAME="debox"
ARCH="all"
DESC="Container manager for desktop applications on Debian"
BUILD_DIR="build/debian"
SOURCE_DIR="debox"
DOCS_DIR="docs"

# System dependencies (Debian Trixie)
DEPENDS="python3, podman, python3-typer, python3-rich, python3-yaml, python3-requests, python3-pil"

# Colors
GREEN="\033[0;32m"
YELLOW="\033[0;33m"
BLUE="\033[0;34m"
RED="\033[0;31m"
NC="\033[0m"

echo -e "${YELLOW}--- Starting Debox Build Process ---${NC}"

# Check for required tools
command -v dpkg-parsechangelog >/dev/null 2>&1 || { echo -e "${RED}Error: 'dpkg-dev' package is missing.${NC}"; exit 1; }
command -v dpkg-deb >/dev/null 2>&1 || { echo -e "${RED}Error: 'dpkg-deb' is missing.${NC}"; exit 1; }

if [ ! -f "debian/changelog" ]; then
    echo -e "${RED}Error: debian/changelog not found. Run from project root.${NC}"
    exit 1
fi

VERSION=$(dpkg-parsechangelog -S Version)
MAINTAINER=$(dpkg-parsechangelog -S Maintainer)

if [ -z "$MAINTAINER" ]; then
    DEBFULLNAME="${DEBFULLNAME:-$(git config user.name || true)}"
    DEBEMAIL="${DEBEMAIL:-$(git config user.email || true)}"
    if [ -n "$DEBFULLNAME" ] && [ -n "$DEBEMAIL" ]; then
        MAINTAINER="$DEBFULLNAME <$DEBEMAIL>"
    else
        echo -e "${RED}Error: Could not determine package Maintainer from debian/changelog or git config.${NC}"
        exit 1
    fi
fi

DEB_FILENAME="${APP_NAME}_${VERSION}_${ARCH}.deb"

echo -e "${BLUE}-> Building Version: ${VERSION}${NC}"
echo "   Maintainer: ${MAINTAINER}"

echo "-> Cleaning up old artifacts..."
rm -f "${APP_NAME}"_*.deb "${APP_NAME}"_*.deb.asc SHA256SUMS

# 1. Prepare clean build directory
echo "-> Preparing build directory..."
rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR/DEBIAN"
mkdir -p "$BUILD_DIR/usr/bin"
mkdir -p "$BUILD_DIR/usr/lib/$APP_NAME"
mkdir -p "$BUILD_DIR/usr/share/man/man1"
mkdir -p "$BUILD_DIR/usr/share/man/man5"

# 2. Generate Binary Control File
echo "-> Generating binary control file at $BUILD_DIR/DEBIAN/control..."
SECTION="utils"
PRIORITY="optional"

cat <<EOF > "$BUILD_DIR/DEBIAN/control"
Package: $APP_NAME
Version: $VERSION
Architecture: $ARCH
Maintainer: $MAINTAINER
Depends: $DEPENDS
Section: $SECTION
Priority: $PRIORITY
Description: $DESC
 Debox allows you to run desktop applications in isolated Podman containers
 with seamless integration (icons, mime types). It manages the container lifecycle,
 updates, and configuration using declarative YAML files.
EOF

# 3. Copy source code
echo "-> Copying source code to /usr/lib/$APP_NAME..."
cp -r "$SOURCE_DIR" "$BUILD_DIR/usr/lib/$APP_NAME/"
find "$BUILD_DIR/usr/lib/$APP_NAME" -name "__pycache__" -type d -exec rm -rf {} +
find "$BUILD_DIR/usr/lib/$APP_NAME" -name "*.egg-info" -type d -exec rm -rf {} +

# 4. Create entry point script
echo "-> Creating entry point script /usr/bin/$APP_NAME..."
cat <<EOF > "$BUILD_DIR/usr/bin/$APP_NAME"
#!/bin/sh
# Wrapper script for debox
export PYTHONPATH="/usr/lib/$APP_NAME"
exec python3 -m debox.cli "\$@"
EOF
chmod 755 "$BUILD_DIR/usr/bin/$APP_NAME"

# 5. Copy the profile script
mkdir -p "$BUILD_DIR/etc/profile.d"
echo "-> Installing /etc/profile.d/debox.sh..."
cp "scripts/debox.sh" "$BUILD_DIR/etc/profile.d/"
chmod 644 "$BUILD_DIR/etc/profile.d/debox.sh"

# 6. Generate Manual (Man Pages)
if command -v pandoc >/dev/null 2>&1; then
    echo "-> Generating man pages..."

    MAN_DATE=$(LC_ALL=C date '+%B %Y')

    if [ -f "$DOCS_DIR/${APP_NAME}.1.md" ]; then
        echo "   -> debox.1"
        pandoc "$DOCS_DIR/${APP_NAME}.1.md" -s -t man \
            -V footer="Debox $VERSION" \
            -V date="$MAN_DATE" \
            -o "$BUILD_DIR/usr/share/man/man1/${APP_NAME}.1"
        gzip -f "$BUILD_DIR/usr/share/man/man1/${APP_NAME}.1"
    fi

    if [ -f "$DOCS_DIR/${APP_NAME}.yml.5.md" ]; then
        echo "   -> debox.yml.5"
        pandoc "$DOCS_DIR/${APP_NAME}.yml.5.md" -s -t man \
            -V footer="Debox $VERSION" \
            -V date="$MAN_DATE" \
            -o "$BUILD_DIR/usr/share/man/man5/${APP_NAME}.yml.5"
        gzip -f "$BUILD_DIR/usr/share/man/man5/${APP_NAME}.yml.5"
    fi
else
    echo "   WARNING: 'pandoc' is not installed. Skipping man page generation."
fi

# 7. Build package
echo "-> Building .deb package..."
dpkg-deb --root-owner-group --build "$BUILD_DIR" "$DEB_FILENAME"

# 8. Generate SHA256 checksum
sha256sum "$DEB_FILENAME" > SHA256SUMS
echo "-> Checksum written to SHA256SUMS"

echo -e "${GREEN}✅ Success! Package created: ${DEB_FILENAME}${NC}"
echo "To install: sudo apt install ./${DEB_FILENAME}"
