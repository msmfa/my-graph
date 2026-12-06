#!/bin/sh
# Wait for GraphDB, then create each repository that is not there yet.
set -eu
graphdb="http://graphdb:7200"

until curl --silent --fail --output /dev/null "$graphdb/rest/repositories"; do
  echo "waiting for GraphDB"
  sleep 2
done

for name in learning-platform learning-platform-test; do
  if curl --silent --fail --output /dev/null "$graphdb/rest/repositories/$name"; then
    echo "$name is already there"
  else
    curl --silent --show-error --fail -X POST \
      --header "Content-Type: multipart/form-data" \
      --form "config=@/config/$name.ttl" \
      "$graphdb/rest/repositories"
    echo "created $name"
  fi
done
