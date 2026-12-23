#!/bin/sh
# Run every check, push the current branch and open a pull request.
# Every requirement is tested first, so it stops before changing anything.
set -eu

fail() {
    echo "make pr: $1" >&2
    exit 1
}

command -v gh >/dev/null 2>&1 || fail "the GitHub CLI is missing. Install it: sudo apt install gh"
gh auth status >/dev/null 2>&1 || fail "you are not signed in to GitHub. Run: gh auth login"
[ -x .venv/bin/python ] || fail "there is no .venv yet. Run: make install"
changes=$(git status --short)
[ -z "$changes" ] || fail "these files are not committed. Commit, delete or stash them first:
$changes"

branch=$(git branch --show-current)
[ -n "$branch" ] || fail "you are not on a branch"
git fetch --quiet origin main
if [ "$branch" = main ]; then
    [ "$(git rev-list --count origin/main..HEAD)" -gt 0 ] || fail "main has nothing new"
    branch="work-$(date +%Y%m%d-%H%M%S)"
    git switch --create "$branch"
fi
[ "$(git rev-list --count origin/main..HEAD)" -gt 0 ] || fail "$branch has nothing new"

make check

git push --set-upstream origin "$branch"
if gh pr view "$branch" --json state --jq .state 2>/dev/null | grep -q OPEN; then
    echo "The pull request for $branch already exists and is now up to date."
else
    gh pr create --base main --head "$branch" --fill
fi
gh pr view "$branch" --json url --jq .url
