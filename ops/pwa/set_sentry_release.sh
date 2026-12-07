#!/bin/bash

# Install the cli
curl -sL https://sentry.io/get-cli/ | SENTRY_CLI_VERSION=4.6.0 bash

VERSION=$(sentry release propose-version)

# Create a release
sentry release create "$VERSION"

# Associate commits with the release
sentry release set-commits "$VERSION" --auto

# Finalize
sentry release finalize "$VERSION"
