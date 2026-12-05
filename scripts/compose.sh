#!/bin/sh
# Shared helper: prints the docker compose command for the production stack, or the test stack
# when YTAUTO_STACK=test. Sourced by the other scripts.
repo_root=$(cd "$(dirname "$0")/.." && pwd)
if [ "${YTAUTO_STACK:-prod}" = "test" ]; then
  COMPOSE="docker compose -p ytauto-test --env-file $repo_root/.env.test -f $repo_root/docker-compose.yml -f $repo_root/docker-compose.test.yml"
else
  COMPOSE="docker compose -p ytauto --env-file $repo_root/.env -f $repo_root/docker-compose.yml"
fi
