# SmartCart - project orientation

This file summarizes the product specification dated 9 December 2026. Verify every detail in the current repository before relying on it.

## Product intent

SmartCart is an Israeli grocery shopping assistant. A user builds one list, compares the full basket by supermarket chain and (where available) actual branch or online store, optionally filters products by kashrut level, scans barcodes, and transfers the list into supported retailer carts. The user logs in to the retailer and completes delivery selection and payment; SmartCart must stop before checkout.

Kashrut is an optional product attribute/filter, not the product's target-market definition. The product should work for any household that wants to reduce grocery cost and time.

## Architecture described in the supplied spec

- Web app: static GitHub Pages site, largely a single `site/index.html` using plain JavaScript; PWA/service-worker support and local offline cache.
- Android app: Java WebView wrapper, package `il.smartcart.app`, with barcode scanner, Google sign-in and a second activity for retailer sites/cart injection.
- Price ingestion: official retailer transparency XML (`Stores`, `PriceFull`, `PromoFull`) downloaded from an Israel-hosted Oracle Cloud VM; parser package uses Python and SQLite.
- Data build: JSON exports by city and an online dataset; GitHub Actions pulls published data and deploys the site.
- Firebase Auth + Firestore: user lists/settings; a separate owner layout document.
- Cart automation: `cart.js` retailer-specific adapters; Chrome extension supports desktop flow; adapters depend on retailer site behavior and may break when those sites change.
- Internal tools: owner-only editor, system map/status page, and a WhatsApp bot that was described as coded but not live.

## Risks explicitly noted in the specification

- Price comparisons use one reference branch per chain/city in some views; roughly 8% of products were said to vary across branches. Never describe a reference-branch result as the exact price at the user's chosen branch.
- Price files do not contain live stock or kashrut. Some availability comes only from retailer online catalogues.
- The kashrut dataset in the specification covered about 7,700 of about 84,000 products. Missing kashrut must remain “unknown,” never “kosher by assumption.”
- Delivery fees are partly maintained manually and may become stale.
- Shufersal cart flow was not fully end-to-end tested in the specification.
- Data generation relies on a single cloud server and automated publishing. Publish only after validating the entire new dataset; preserve the last known-good dataset.
- Cart adapters use retailer-specific internal web behavior and are fragile.
- The spec flagged possible legal/terms-of-service issues around retailer images, retailer data and cart automation. Require a professional review before commercial-scale launch.
- Android release signing key is critical. Never read, copy, expose, rotate, replace or commit it.

## Key principles for product changes

1. Exactness beats a large headline number of products/chains.
2. Every displayed price should carry enough provenance: retailer, exact branch or online source, source type, publication/effective date where available, and ingestion time.
3. Distinguish unavailable product, missing price, unknown stock and not-supported online order.
4. Coverage must be shown alongside basket total. A low total with missing items is not a fair winning result.
5. Compare equivalent product sizes/variants; show unit price and label alternatives.
6. Include known delivery fees, minimum-order rules and travel costs in any “cheapest basket” claim; otherwise disclose omissions.
7. Keep kashrut and other household preferences optional and user-controlled.
8. Keep the retailer account credentials and payment flow with the user.
