#!/bin/bash
# Usage: fetch-fork-firestore.sh <maven-dir>
#
# SwineTech: downloads the fork's Android Firestore library into a local Maven
# folder, where the Firestore example apps look for it. A file whose hash is
# wrong is never put there. FORK_FIRESTORE_BASE_URL overrides the download URL.
set -euo pipefail

VERSION='27.1.0-a'
TAG='SwineTech/bom_27.1.0-a.1'
AAR_SHA256='6e5bf6f10ee8f272dd152331c501cef51ee614aae7414aca9af37af8df70d419'
POM_SHA256='9ec5ca4815abe7ef8905524837c702e2c2cfba9b2b7c8b132eb6bffbb3ef4e7d'

base_url="${FORK_FIRESTORE_BASE_URL:-https://github.com/SwineTech-Inc/firebase-android-sdk/releases/download/$TAG}"
target="$1/com/google/firebase/firebase-firestore/$VERSION"
aar="firebase-firestore-$VERSION.aar"
pom="firebase-firestore-$VERSION.pom"

# An earlier copy must not survive a failed download.
rm -f "$target/$aar" "$target/$pom"

download_dir="$(mktemp -d)"
trap 'rm -rf "$download_dir"' EXIT

for file in "$aar" "$pom"; do
  curl --fail --location --retry 3 --silent --show-error --output "$download_dir/$file" "$base_url/$file"
done

(cd "$download_dir" && shasum -a 256 -c - <<SUMS
$AAR_SHA256  $aar
$POM_SHA256  $pom
SUMS
)

mkdir -p "$target"
mv "$download_dir/$aar" "$download_dir/$pom" "$target/"
