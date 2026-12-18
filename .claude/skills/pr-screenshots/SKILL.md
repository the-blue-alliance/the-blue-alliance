---
name: pr-screenshots
description: Capture before/after/diff screenshots of a UI change and publish them to the PR description. Use when opening or updating a PR that changes anything a user can see (PWA routes or components, Jinja templates, CSS, email templates), or when a reviewer asks for the screenshot table.
---

# PR screenshots

The goal is a `## Screenshots` table in the PR body with **Before**, **After**, and **Diff** columns, one row per affected state (empty vs. populated, upcoming vs. finished, light vs. dark mode, hover state for tooltips). Put the changed-pixel percentage under each diff image. Include the diff even when nothing should have changed: 0.00% is the evidence for a refactor or dependency bump.

The PR author captures these; CI posts none. Never commit screenshots or throwaway routes or tests to the feature branch.

## Check layout first

For any change to layout or CSS, check every standard width with worst-case data before capturing: phone (320, 360, 375, 390, 414, 430), tablet (768, 820, 834, 1024), desktop (1280, 1440, 1920), plus 767/768 and 991/992 on Jinja pages (Bootstrap breakpoints). Seed the longest real values: 32- and 64-character keys and secrets, long event and team names, empty optional fields. At each width `document.documentElement.scrollWidth` should equal the window width and no element should extend past its panel. Then look at the screenshots for cramped layouts, which a measurement won't catch. The table only needs the widths where something changed.

## PWA pages and components

For a public route, point the script at the real route and skip step 1.

1. Add a throwaway route, e.g. `pwa/app/routes/shot.tsx`, that renders the component with fixture props inside `<div id="shot">`. Revert the regenerated `app/routeTree.gen.ts` afterwards.
2. Start the dev server on a spare port: `pnpm dev --port 3123 --strictPort`.
3. Capture the branch from `pwa/`: `node scripts/screenshot-route.mjs http://localhost:3123/shot /tmp/after '#shot'` writes `/tmp/after-light.png` and `/tmp/after-dark.png` of that element with the navbar hidden. Any selector works; omit it for the full page.
4. Capture `main` the same way after `git checkout origin/main -- <changed source files>`, then `git checkout HEAD -- <those files>` to restore the branch.

If `pnpm install` leaves Playwright without a browser, run `npx playwright install chromium` once.

## Jinja pages that need a login or seeded data

Account, admin, and suggestion-review pages only render after a login, so render them through the Flask test client and screenshot the saved HTML against the dev server's CSS.

1. Have the dev server up (`docker compose up`); it serves the CSS/JS at `http://localhost:8080`.
2. Write a throwaway pytest in `src/backend/web/handlers/tests/` using the fixtures the real tests use (`web_client`, `login_user`; set `login_user.permissions` and `login_user.has_permission.return_value = True` for gated pages). Seed the models the page needs, `GET` it, and write `response.data` to a file after inserting `<base href="http://localhost:8080/">` right after `<head>`. Run it with `make test ARGS='src/backend/web/handlers/tests/<file> -q -s'`, then delete the file. Redact secrets the page renders (API keys, tokens) in the seed data.
3. Screenshot: `cd pwa && node scripts/screenshot_html.mjs /tmp/after.html /tmp/after.png '[data-testid=...]'`. The script lives in `pwa/` because Node resolves `@playwright/test` from the script's directory. Pass a selector for an element inside the content; the script captures its surrounding content container. Don't target `div.container`, because the navbar is one too.
4. Get the before the same way after `git checkout origin/main -- <changed templates and handlers>`, then `git checkout HEAD -- <those files>`.

Jinja pages that need no login can be captured from `http://localhost:8080` with `pwa/scripts/screenshot-route.mjs`.

## Diff and publish

1. Diff each pair from the repo root: `uv run --group dev python3 ops/pr_screenshots/diff_screenshots.py /tmp/before-light.png /tmp/after-light.png /tmp/diff-light.png`. It paints changed pixels red on a faded copy of the after image and prints the changed percentage.
2. Look at every screenshot before posting it. Identical byte sizes for two supposedly different pages mean the selector grabbed the wrong element.
3. Copy the PNGs into a worktree of the `ci-screenshots` branch as `pr-<N>-<what>-{before,after,diff}-{light,dark}.png`, commit, and push.
4. Reference them in the PR body (not a comment, so the table stays with the description) as `https://github.com/the-blue-alliance/the-blue-alliance/raw/ci-screenshots/<file>`. Update the table when the UI changes after review. Contributors without push access can drag the images into the PR description instead.
