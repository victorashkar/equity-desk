# Vendored axe-core

`axe.min.js` is axe-core 4.14.1 by Deque Systems, unchanged, taken from the
npm package `axe-core@4.14.1` (`npm pack axe-core`). It is licensed under the
Mozilla Public License 2.0 (MPL-2.0); the licence is in `LICENSE` and the
licences of the code it bundles in `LICENSE-3RD-PARTY.txt`, both copied from
the same package.

SHA-256 of `axe.min.js`:
29348999450cdf2849a8e70b7912fc2da85a849da39c0d0d5394f51d4a9ed95c

It is committed so the accessibility check (`scripts/a11y_check.py`) runs in
CI without a network fetch or Node. The script injects it into the page in
headless Chrome and calls `axe.run`; nothing of axe-core is served by the app.
To update it, replace the three files from a newer package and change the
version and hash above (tests/test_accessibility.py checks both).
