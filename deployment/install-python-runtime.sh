#!/bin/sh
set -eu

apk upgrade --no-cache
apk add --no-cache python-3.11 libstdc++ libgomp ttf-dejavu
mkdir -p /usr/share/fonts/truetype
ln -s /usr/share/fonts/ttf-dejavu /usr/share/fonts/truetype/dejavu
test -r /usr/share/fonts/truetype/dejavu/DejaVuSans.ttf
