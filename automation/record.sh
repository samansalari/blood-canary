#!/bin/sh
# Reapply only the snapshot commit on top of concurrent main updates.
# Stop on a conflict so no deployment silently replaces another snapshot.
set -eu
for attempt in 1 2 3; do
    if git push origin HEAD:main; then
        exit 0
    fi
    if [ "$attempt" = 3 ]; then
        exit 1
    fi
    git fetch origin main
    git rebase FETCH_HEAD
done
