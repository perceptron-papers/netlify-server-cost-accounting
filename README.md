# Netlify Server cost accounting

Prices Netlify Server workloads from listed rates: credit value, always-on cost, shared-pool meters, idle tails, Functions break-even, Railway comparison.

The code behind the Perceptron Papers paper [Netlify Server cost accounting](https://perceptronpapers.com/posts/netlify-server-cost-accounting), published here automatically when an editor approved the submission. What is in this repo is the validated tree from the submitted archive, not the raw archive: the exact files the desk's validation extracted, scanned and hashed.

- Article: https://perceptronpapers.com/posts/netlify-server-cost-accounting
- Runs on: Python 3 standard library only: python3 netlify_server_cost.py
- Perceptron submission bad8b443-ff83-4c6f-871e-c55d515b1b96 (marker line: repo publishing checks for it, do not remove)

## Validation

Archive code.zip, sha256 e946e5e4ca69b1f8..., validated 2026-12-16T17:56:39.978Z. 2 files in the validated tree.

- extract: passed. 2 files extracted under the size and path guards; 0 entries excluded.
- secret scan: passed. No known secret patterns or secret-bearing filenames in the extracted files.
- structure: passed. No package.json at the archive root.
- build smoke: skipped. Submitted code is never executed in the web service. Install, build and run checks belong to a sandbox runner, which is not wired in yet.

## Run it

See the files at the root of this repo and the paper for how the code runs.
