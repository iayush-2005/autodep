#!/bin/sh
# Tag the current version on main. GitHub then builds it and waits for approval to publish.
set -eu

fail() {
    echo "make release: $1" >&2
    exit 1
}

command -v gh >/dev/null 2>&1 || fail "the GitHub CLI is missing. Install it: sudo apt install gh"
gh auth status >/dev/null 2>&1 || fail "you are not signed in to GitHub. Run: gh auth login"
[ -x .venv/bin/python ] || fail "there is no .venv yet. Run: make install"
[ "$(git branch --show-current)" = main ] || fail "switch to main first: git switch main"
changes=$(git status --short)
[ -z "$changes" ] || fail "these files are not committed. Commit, delete or stash them first:
$changes"
git fetch --quiet --tags origin main
commit=$(git rev-parse HEAD)
[ "$commit" = "$(git rev-parse origin/main)" ] || fail "main differs from GitHub. Run: git pull"

version=$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' autodep/__init__.py)
tag="v$version"
.venv/bin/python scripts/release_notes.py "$tag" >/dev/null
if git rev-parse --quiet --verify "refs/tags/$tag" >/dev/null; then
    fail "$tag exists already. Raise the version in autodep/__init__.py and CHANGELOG.md"
fi

result=$(gh run list --workflow ci.yml --branch main --commit "$commit" --limit 1 \
    --json status,conclusion --jq '.[0] | "\(.status) \(.conclusion)"')
[ "$result" = "completed success" ] || fail "the checks for main are not green (${result:-no run}). See: gh run list"

printf 'Tag %s and start the release? A published version can never be replaced. [y/N] ' "$tag"
read -r answer
case "$answer" in y | Y | yes) ;; *) fail "nothing was changed" ;; esac

git tag --annotate "$tag" --message "autodep $version"
git push origin "refs/tags/$tag"
echo "Now open this page, wait for the build, and approve the pypi step:"
echo "  $(gh repo view --json url --jq .url)/actions/workflows/release.yml"
