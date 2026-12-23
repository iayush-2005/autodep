#!/bin/sh
# Wait for the checks on GitHub, merge this branch's pull request, and update main.
set -eu

fail() {
    echo "make merge: $1" >&2
    exit 1
}

command -v gh >/dev/null 2>&1 || fail "the GitHub CLI is missing. Install it: sudo apt install gh"
gh auth status >/dev/null 2>&1 || fail "you are not signed in to GitHub. Run: gh auth login"
[ -z "$(git status --porcelain)" ] || fail "some changes are not committed. Commit them first"
branch=$(git branch --show-current)
[ -n "$branch" ] && [ "$branch" != main ] || fail "switch to the branch of the pull request first"

ask() { gh pr view "$branch" --json "$1" --jq ".$1" 2>/dev/null || true; }

commit=$(git rev-parse HEAD)
state=$(ask state)
case "$state" in
    OPEN) ;;
    MERGED) fail "this pull request is merged already. Run: git switch main && git pull" ;;
    *) fail "there is no open pull request for $branch. Run: make pr" ;;
esac

# GitHub needs a moment after a push before it knows the new commit and starts the checks.
echo "Waiting for GitHub to start the checks..."
tries=0
while :; do
    head=$(ask headRefOid)
    number=$(gh pr checks "$branch" --required --json name --jq length 2>/dev/null || true)
    [ "$head" = "$commit" ] && [ "${number:-0}" -gt 0 ] && break
    tries=$((tries + 1))
    if [ "$tries" -ge "${MERGE_TRIES:-60}" ]; then
        [ "$head" = "$commit" ] || fail "GitHub has a different version of $branch. Run: make pr"
        fail "GitHub did not start any checks. See: gh run list"
    fi
    sleep "${MERGE_WAIT:-5}"
done

gh pr checks "$branch" --required --watch || fail "the checks failed. See: gh run view --log-failed"
gh pr merge "$branch" --squash --delete-branch --match-head-commit "$commit"
git switch --quiet main
git pull --quiet --ff-only
echo "Merged. main is up to date at $(git log -1 --format='%h %s')."
