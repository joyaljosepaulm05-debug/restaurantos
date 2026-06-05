#!/bin/bash
set -e

echo ""
echo "╔══════════════════════════════════════════╗"
echo "║   Restaurant OS — macOS App Builder      ║"
echo "╚══════════════════════════════════════════╝"
echo ""

ROOT="$(cd "$(dirname "$0")" && pwd)"

# ── Step 1: Build Django binary ─────────────────────────────────────────────
echo "▶ Step 1/4 — Building Django backend with PyInstaller..."
cd "$ROOT/restaurant_os"
source venv/bin/activate
pip install waitress pyinstaller --quiet
pyinstaller django_server.spec --clean --noconfirm
echo "✓ Django binary built → dist/django_server/"

# ── Step 2: Build Next.js ────────────────────────────────────────────────────
echo ""
echo "▶ Step 2/4 — Building Next.js frontend..."
cd "$ROOT/restaurant-pos"
npm run build
echo "✓ Next.js built → .next/standalone/"

# ── Step 3: Copy static files into standalone ────────────────────────────────
echo ""
echo "▶ Step 3/4 — Copying static assets into standalone..."
cp -r "$ROOT/restaurant-pos/.next/static" \
      "$ROOT/restaurant-pos/.next/standalone/.next/static"

if [ -d "$ROOT/restaurant-pos/public" ]; then
  cp -r "$ROOT/restaurant-pos/public" \
        "$ROOT/restaurant-pos/.next/standalone/public"
fi
echo "✓ Static assets copied"

# ── Step 4: Build Electron app ───────────────────────────────────────────────
echo ""
echo "▶ Step 4/4 — Building macOS app with Electron..."
cd "$ROOT/restaurant-macos"
npm install --quiet
npm run build
echo ""
echo "╔══════════════════════════════════════════╗"
echo "║   ✅ Build complete!                      ║"
echo "║   Output: restaurant-macos/dist/         ║"
echo "╚══════════════════════════════════════════╝"
echo ""
echo "  • Restaurant OS.dmg  — installer for distribution"
echo "  • Restaurant OS.app  — drag to /Applications"
echo ""