#!/bin/sh
# code-server fixé par version et empreinte, pour T-EXT-16
# (specification-extension.md §10). Téléchargé une fois dans .cache/code-server/ ;
# affiche le chemin du programme. Jamais installé en production.

set -eu
cd "$(dirname "$0")/.."

VERSION=4.151.0
case "$(uname -s)-$(uname -m)" in
    Linux-x86_64) PLATFORM=linux-amd64 SHA256=91df6a8166151ff511b353a9e6b55eb07ac510c72f22d1ec2b6283e97a3bdd1a ;;
    Linux-aarch64) PLATFORM=linux-arm64 SHA256=c63a93feaf4f902ca3af7a0ce784777d0a0abbcfcf29376a722406696b75b4ef ;;
    Darwin-x86_64) PLATFORM=macos-amd64 SHA256=91fd50e7cc3671f37975b97d4ae47fd91d8e5a4a65fcc4a8c6b15dfa6b8457f8 ;;
    Darwin-arm64) PLATFORM=macos-arm64 SHA256=8c52d4e66586bd2ba4c5d29ebd013d9a6a6f0e66f4d7ce65f56c9d09aa78cdc5 ;;
    *)
        echo "code-server : pas d'archive pour $(uname -s)-$(uname -m)" >&2
        exit 1
        ;;
esac

NAME="code-server-$VERSION-$PLATFORM"
CACHE=.cache/code-server
PROGRAM="$CACHE/$NAME/bin/code-server"
# L'archive est gardée (la CI la met en cache) ; son empreinte est vérifiée à
# chaque extraction, qu'elle vienne du réseau ou du cache.
ARCHIVE="$CACHE/$NAME.tar.gz"
if [ ! -x "$PROGRAM" ]; then
    mkdir -p "$CACHE"
    if [ ! -f "$ARCHIVE" ]; then
        curl -fsSL --proto '=https' -o "$ARCHIVE.partiel" \
            "https://github.com/coder/code-server/releases/download/v$VERSION/$NAME.tar.gz"
        mv "$ARCHIVE.partiel" "$ARCHIVE"
    fi
    if command -v sha256sum > /dev/null; then
        FOUND=$(sha256sum "$ARCHIVE" | cut -d' ' -f1)
    else
        FOUND=$(shasum -a 256 "$ARCHIVE" | cut -d' ' -f1)
    fi
    if [ "$FOUND" != "$SHA256" ]; then
        rm -f "$ARCHIVE"
        echo "code-server : empreinte inattendue $FOUND" >&2
        exit 1
    fi
    tar -xzf "$ARCHIVE" -C "$CACHE"
fi
echo "$PWD/$PROGRAM"
