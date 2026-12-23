#!/bin/sh
# Wait for the checks on GitHub, merge this branch's pull request, and update main.
set -eu

fail() {
    echo "make merge: $1" >&2
    exit 1
}

command -v gh >/dev/null 2>&1 || fail "the GitHub CLI is missing. Install it: sudo apt install gh"
gh auth status >/dev/null 2>&1 || fail "you are not signed in to GitHub. Run: gh auth login"
changes=$(git status --short)
[ -z "$changes" ] || fail "these files are not committed. Commit, delete or stash them first:
$changes"
branch=$(git branch --show-current)
[ -n "$branch" ] && [ "$branch" != main ] || fail "switch to the branch of the pull request first"

# One question to GitHub answers everything. Ubuntu's gh (2.46) is older than most examples
# online: its `gh pr checks` has no --json option, so `gh pr view` is used instead.
# Prints: STATE COMMIT RESULT, where RESULT is NONE, STARTED, RUNNING, SUCCESS, FAILURE, ...
# The final check only appears once all others are done, so STARTED is normal for a while.
look() {
    gh pr view "$branch" --json state,headRefOid,statusCheckRollup --jq '
        (.statusCheckRollup // []) as $all
        | ($all | map(select(.name == "All checks passed")) | last) as $final
        | [.state, .headRefOid,
           (if $final != null then
                (if $final.status == "COMPLETED" then $final.conclusion else "RUNNING" end)
            elif ($all | length) > 0 then "STARTED"
            else "NONE" end)]
        | join(" ")'
}

commit=$(git rev-parse HEAD)
wait=${MERGE_WAIT:-5}
tries=0 none=0 errors=0 shown=
while :; do
    # Errors from gh stay visible. A short network problem should not end the wait.
    if answer=$(look); then
        errors=0
    else
        errors=$((errors + 1))
        [ "$errors" -lt 3 ] || fail "GitHub could not be asked about $branch. Is there a pull request? Run: make pr"
        sleep "$wait"
        continue
    fi
    state=${answer%% *} result=${answer##* } head=${answer#* }
    head=${head%% *}
    case "$state" in
        OPEN) ;;
        MERGED) fail "this pull request is merged already. Run: git switch main && git pull" ;;
        *) fail "the pull request for $branch is closed. Run: make pr" ;;
    esac

    if [ "$head" != "$commit" ]; then
        result=NONE
    fi
    case "$result" in
        SUCCESS) break ;;
        NONE) none=$((none + 1)) message="Waiting for GitHub to start the checks..." ;;
        STARTED | RUNNING) message="The checks are running, usually for about two minutes..." ;;
        *) fail "the checks failed ($result). See: gh run list, then gh run view --log-failed" ;;
    esac
    if [ "$message" != "$shown" ]; then
        echo "$message"
        shown=$message
    fi
    if [ "$none" -ge "${MERGE_START_TRIES:-36}" ]; then
        [ "$head" = "$commit" ] || fail "GitHub has a different version of $branch. Run: make pr"
        fail "GitHub has not started any checks. See: gh run list"
    fi
    tries=$((tries + 1))
    [ "$tries" -lt "${MERGE_TRIES:-360}" ] || fail "the checks are taking too long. See: gh run list"
    sleep "$wait"
done
echo "All checks passed."

# GitHub refuses the merge if the branch has changed since the checks were read.
gh pr merge "$branch" --squash --delete-branch --match-head-commit "$commit"
git switch --quiet main
git pull --quiet --ff-only
echo "Merged. main is up to date at $(git log -1 --format='%h %s')."
