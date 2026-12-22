#!/bin/bash
# openapi-ts generates code through the TypeScript 6 compiler API, which TypeScript 7 doesn't ship.
# Run it from a throwaway install next to TS 6, and keep the configs to type-only imports so they
# don't load the project's copy (which resolves TS 7 and crashes). Drop this once openapi-ts supports TS 7.
set -e
OPENAPI_TS="pnpm dlx --package @hey-api/openapi-ts@0.99.0 --package typescript@npm:@typescript/typescript6@6.0.2 openapi-ts"

$OPENAPI_TS -f openapi-ts/read.config.ts
$OPENAPI_TS -f openapi-ts/mobile.config.ts
$OPENAPI_TS -f openapi-ts/colors.config.ts
$OPENAPI_TS -f openapi-ts/moderation.config.ts

pnpm exec prettier --write app/api/tba/read app/api/tba/mobile app/api/colors app/api/tba/moderation
