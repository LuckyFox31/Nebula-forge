#!/usr/bin/env bash
#
# Generates the icons of the Observatory (observatory/public/) from the maintainer's logos
# (observatory/brand/), with ImageMagick on this Mac (brew install imagemagick):
#
#   favicon.png           the mark, night to indigo, 32 px, for a light browser
#   favicon-dark.png      the mark, white to lavender, 32 px, for a dark browser
#   apple-touch-icon.png  the app icon, 180 px, a full square without rounded corners (iOS rounds it)
#
# The PNGs at four times the size are the sources: the SVG renderer of ImageMagick does not draw
# their gradients. The icons are committed; run this script again only when the logos change.
#
#   scripts/observatory-icons.sh

set -euo pipefail

FORGE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BRAND="$FORGE/observatory/brand"
PUBLIC="$FORGE/observatory/public"

# The mark, centred on a transparent square: it is a little wider than tall.
mark() {
  magick "$BRAND/$1" -background none -filter Lanczos -resize 32x32 \
    -gravity center -extent 32x32 -strip "PNG32:$PUBLIC/$2"
}
mark Nebula-icon-light-4x.png favicon.png
mark Nebula-icon-dark-4x.png favicon-dark.png

# The app icon on its own night colour: the transparent rounded corners of the source are filled, so
# that no Device shows them black.
magick "$BRAND/Nebula-app-icon-dark-4x.png" -background "#121030" -flatten -filter Lanczos \
  -resize 180x180 -alpha off -strip "PNG24:$PUBLIC/apple-touch-icon.png"
