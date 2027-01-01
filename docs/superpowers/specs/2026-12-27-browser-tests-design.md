# Browser tests and page check: design

Status: awaiting approval

## Intent

Run automated checks with GitHub Actions, so a change that breaks the journal is
noticed before it reaches `main`, which GitHub Pages publishes straight away.

## Scope (decided by Greg)

- A branch from `main`: `feature/browser-tests`.
- Browser tests and a page check only. No server, database or sync tests.

## Approaches

| Approach | Trade-off |
|---|---|
| **Python + Playwright (proposed)** | Matches the Python tests on the sync branch. Needs no Node, which isn't installed in WSL. |
| Node + Playwright | Playwright's own test runner has better reports and retries, but adds `package.json` and `node_modules` to a project with no package manager. |
| Page check without a browser | Fast, but only finds syntax errors, and browser tests were asked for. |

## Design

Files:

- `.github/workflows/tests.yml`: one job on Ubuntu with Chromium. Runs on every
  push and pull request. Read-only permissions, no secrets.
- `tests/test_page.py`: the tests, using Python's `unittest` and Playwright.
- `tests/requirements.txt`: Playwright, pinned to one version.
- `tests/.gitignore`: the local Python setup and downloaded browser.
- `docs/DEVELOPER.md`: a short section on running the tests.

The tests serve the repo folder on a free local port and give each test a fresh
browser profile. Requests to other sites are blocked, so runs don't depend on
Google Fonts or reach the GoatCounter visit counter. The time zone is fixed.

**Page check**

1. The journal opens with no JavaScript errors, including syntax errors.
2. Every page in the side menu opens without errors, with sample data loaded.

**Browser tests**

3. Importing a small CSV shows the expected trade count and net P&L.
4. Importing the same CSV again adds nothing.
5. Imported trades are still there after a reload.
6. A backup exported from one browser profile restores into an empty one with
   the same trades and journal text.
7. Loading and then removing sample data leaves the journal empty.

The CSV text lives inside the test file, because `.gitignore` excludes `*.csv`.

## Non-goals

- Firefox and Safari, screenshot comparisons, and each broker's CSV format.
- Changes to `index.html`. If a test finds a bug, report it separately.
- Blocking merges or deploys. That is a repo setting for d-rozier to choose.

## Left to the builder

Selectors, helper functions, and the exact CSV values.
