#!/bin/sh
# Builds site/index.html from the SmartCart page (smartcart/smartcart.html, the same source as the artifact).
set -e
cd "$(dirname "$0")"
SRC=${1:-../smartcart/smartcart.html}
{
  printf '<!doctype html>\n<html dir="rtl" lang="he"><head><meta charset="utf-8">\n'
  printf '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">\n'
  printf '<meta name="theme-color" content="#0a8f55"><link rel="icon" href="icon.svg"><link rel="apple-touch-icon" href="apple-touch-icon.png">\n'
  printf '<link rel="manifest" href="manifest.webmanifest">\n'
  cat "$SRC"
} > site/index.html
cp ../smartcart/extension/cart.js android/app/src/main/assets/cart.js
