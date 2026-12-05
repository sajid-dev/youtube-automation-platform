#!/bin/sh
# Points git at the repository's hooks (.githooks/), enabling the gitleaks pre-commit scan.
set -eu
cd "$(git rev-parse --show-toplevel)"
chmod +x .githooks/*
git config core.hooksPath .githooks
echo "git hooks installed (core.hooksPath=.githooks)"
