#!/bin/bash
set -e

# Ensure we are in project root
if [ ! -d "debian" ] || [ ! -f "debian/changelog" ]; then
    echo "Error: debian/changelog not found. Run this from project root."
    exit 1
fi

command -v dch >/dev/null 2>&1 || { echo "Error: 'devscripts' package (dch) is missing."; exit 1; }
command -v dpkg-parsechangelog >/dev/null 2>&1 || { echo "Error: 'dpkg-dev' package is missing."; exit 1; }

# Setup Identity
export DEBFULLNAME="${DEBFULLNAME:-$(git config user.name)}"
export DEBEMAIL="${DEBEMAIL:-$(git config user.email)}"

if [ -z "$DEBFULLNAME" ] || [ -z "$DEBEMAIL" ]; then
    echo "Error: Git user.name or user.email not set."
    exit 1
fi

TYPE=$1
MSG=$2

if [ -z "$MSG" ]; then
    MSG="Update version ($TYPE)"
fi

current_ver=$(dpkg-parsechangelog -S Version)
base_ver=$(echo "$current_ver" | cut -d- -f1)
IFS='.' read -r -a PARTS <<< "$base_ver"
MAJOR=${PARTS[0]}
MINOR=${PARTS[1]}
PATCH=${PARTS[2]}

new_ver=""

case "$TYPE" in
    "major")
        NEW_MAJOR=$((MAJOR + 1))
        new_ver="${NEW_MAJOR}.0.0-1"
        dch --newversion "$new_ver" --distribution trixie "$MSG"
        ;;
    "minor")
        NEW_MINOR=$((MINOR + 1))
        new_ver="${MAJOR}.${NEW_MINOR}.0-1"
        dch --newversion "$new_ver" --distribution trixie "$MSG"
        ;;
    "patch"|"bugfix")
        NEW_PATCH=$((PATCH + 1))
        new_ver="${MAJOR}.${MINOR}.${NEW_PATCH}-1"
        dch --newversion "$new_ver" --distribution trixie "$MSG"
        ;;
    "rel"|"package")
        dch -i --distribution trixie "$MSG"
        new_ver=$(dpkg-parsechangelog -S Version)
        ;;
    *)
        echo "Usage: $0 {major|minor|patch|rel} [message]"
        exit 1
        ;;
esac

echo "Bumping version: $current_ver -> $new_ver"

echo "   Updating README.md to version $new_ver..."
sed -i "s/debox_[0-9]\+\.[0-9]\+\.[0-9]\+\(-[0-9]\+\)\?_all\.deb/debox_${new_ver}_all.deb/g" README.md

git add README.md debian/changelog
git commit -m "Bump version to $new_ver"
git tag -s "v$new_ver" -m "Release $new_ver"

echo "✅ Bumped to $new_ver and created signed tag v$new_ver."
echo "   Push with: git push origin --follow-tags"
