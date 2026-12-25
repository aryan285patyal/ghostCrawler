#!/usr/bin/env bash
# Build the page into website/dist, ready for any static host.
#   website/build.sh          small and slow to build, for publishing
#   website/build.sh --dev    quick and large, for looking at
# Needs Rust with the wasm32-unknown-unknown target, and the wasm-bindgen CLI at the version in Cargo.lock.
# Uses wasm-opt (from binaryen) too if it is there. SITE_URL is where the page will live.
set -euo pipefail
cd "$(dirname "$0")"
SITE_URL="${SITE_URL:-https://aryan285patyal.github.io/ghostCrawler/}"
target="${CARGO_TARGET_DIR:-target}"
profile=release flags=(--release)
if [[ "${1:-}" == --dev ]]; then profile=debug flags=(); fi

need=$(grep -A1 '^name = "wasm-bindgen"$' Cargo.lock | sed -n 's/^version = "\(.*\)"$/\1/p')
have=$(wasm-bindgen --version | cut -d' ' -f2)
if [[ "$need" != "$have" ]]; then echo "wasm-bindgen is $have, but Cargo.lock needs $need" >&2; exit 1; fi

# Panic messages name source files: keep this PC's folders and user name out of a public file.
home="$HOME"
if command -v cygpath >/dev/null; then home=$(cygpath -w "$HOME"); fi
CARGO_ENCODED_RUSTFLAGS="--remap-path-prefix=$home=~" cargo build --locked --lib --target wasm32-unknown-unknown ${flags[@]+"${flags[@]}"}
cargo build --locked

rm -rf dist
mkdir -p dist
cp -r public/. dist/
wasm-bindgen --target web --no-typescript --remove-name-section --out-dir dist/app "$target/wasm32-unknown-unknown/$profile/ghostcrawler_site.wasm"
if [[ "$profile" == release ]] && command -v wasm-opt >/dev/null; then
    # Only what every browser with WebGPU has. --all-features writes files that some can't read.
    wasm-opt -Oz --enable-bulk-memory --enable-nontrapping-float-to-int --enable-sign-ext --enable-reference-types --enable-multivalue --enable-mutable-globals \
        -o dist/app/small.wasm dist/app/ghostcrawler_site_bg.wasm
    mv dist/app/small.wasm dist/app/ghostcrawler_site_bg.wasm
fi

# The app lays itself out at each breakpoint and writes the page into the template. Run from
# public/, so that it finds the pictures.
site="$(cd "$target" && pwd)/debug/site"
out="$PWD/dist"
sed "s|__URL__|$SITE_URL|g" index.html > dist/index.html
if command -v cygpath >/dev/null; then out=$(cygpath -m "$out"); fi
(cd public && "$site" --html "$out/index.html" --html-widths 320,360,390,430,560,760,1000,1168 --html-template "$out/index.html"
    SITE_LIVE=1 SITE_W=1200 SITE_H=630 "$site" --snap "$out/og.png" --size 1200x630 --scale 1 --at 1)
# How much there is to load, for the loading screen.
sed -i "s|__WASM_BYTES__|$(wc -c < dist/app/ghostcrawler_site_bg.wasm | tr -d ' ')|" dist/index.html
touch dist/.nojekyll
du -sh dist
