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
  printf '<meta name="smartcart-build" content="%s">\n' "$(date +%s)"
  # The phone app keeps the page in its cache for a few minutes: check for a newer build and reload once.
  printf '%s\n' "<script>(function(){try{var b=document.querySelector('meta[name=smartcart-build]').content;if(window.parent!==window||!/^https?:/.test(location.protocol))return;fetch(location.href.split('#')[0],{cache:'reload'}).then(function(r){return r.text()}).then(function(t){var m=t.match(/smartcart-build\" content=\"(\\d+)/);if(m&&m[1]!==b&&sessionStorage.getItem('sc-upd')!==m[1]){sessionStorage.setItem('sc-upd',m[1]);location.reload()}}).catch(function(){})}catch(e){}})()</script>"
  cat "$SRC"
} > site/index.html
cp ../smartcart/extension/cart.js android/app/src/main/assets/cart.js
cp ../smartcart/extension/cart.js site/cart.js
