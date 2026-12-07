#!/bin/bash
# Deploy new commits on origin/master. Run from root's crontab on the host (sudo crontab -e):
#   */15 * * * * bash /home/user1/apps/starlink-data-tracker/scripts/deploy.sh >> /var/log/starlink-deploy.log 2>&1
# The braces make bash read the whole script before running it, so the pull can safely update this file.
{
set -euo pipefail
cd /home/user1/apps/starlink-data-tracker
exec 9>/run/lock/starlink-deploy.lock; flock -n 9 || exit 0   # skip if the last deploy is still running

git() { sudo -u user1 git "$@"; }          # keep the checkout owned by user1
git fetch --quiet origin master
if [ "$(git rev-parse HEAD)" = "$(git rev-parse origin/master)" ]; then exit 0; fi

changed=$(git diff --name-only HEAD origin/master)
git merge --ff-only --quiet origin/master   # stops on a diverged checkout instead of leaving conflict markers

if grep -qxE 'requirements\.txt|Dockerfile|docker-compose\.yml' <<<"$changed"; then
  docker compose up -d --build               # new packages: rebuild the image
else
  docker compose restart web-starlink-track  # new code: restart, which runs migrations before gunicorn
fi
echo "$(date -Is) deployed $(git rev-parse --short HEAD)"
exit
}
