# Review, approval and moderation

## Flow

1. A contributor opens a pull request that adds or updates one `extensions/<id>/` folder.
2. The **Validate** workflow runs `tools/store.py validate --base origin/main`. It reads files only and never executes anything from a submission. It checks:
   - the package decodes with Stitchy's structure, uses a supported format, stays within Stitchy's limits (1 MB, 500 components, 12 extra sources, 10 automations) and has no unknown fields;
   - HTTPS only, public hosts only, no templates in hosts, tokens only on the first API;
   - no secrets, tokens, email addresses or local paths;
   - the SHA-256 in `listing.json` matches the package;
   - id, names, versions and dates are well formed, versions go up, and `stitchy.min` supports the package format;
   - declared permissions equal what the package does;
   - only expected files are present, screenshots and images are real PNG or JPEG files within size limits;
   - no duplicate ids, names or identical packages across listings;
   - published versions and packages were not changed or deleted.
3. A maintainer reviews what CI cannot judge:
   - The pull request author is the listed `author.github` (or has permission to submit for them). It changes only one extension folder.
   - The description is accurate, and screenshots are real.
   - The data sources are legitimate public services, used within their terms. No tracking, no scraping behind logins, no hosts that serve ads or collect data.
   - Import the package in Stitchy and look at it: the layout works, links and images go where expected, automations are not spammy (sensible cooldowns).
   - The name does not impersonate another product or extension.
4. The maintainer merges. The **Catalog** workflow rebuilds `catalog.json` on `main`, and the extension appears in the Store.

Only maintainers merge. Nobody, including the Store owner, merges a pull request with failing checks.

## Updates

An update adds `packages/<new version>.stitchyext` and appends an entry to `versions`. It goes through the same review. Pay special attention to new hosts or new permissions.

## Statuses, moderation and removal

| Status | Meaning in Stitchy |
|---|---|
| `published` | Listed, searchable, installable. |
| `unlisted` | Not shown in lists or search, but still installable and updatable by people who have it. |
| `deprecated` | Not shown to new users. People who have it see `statusReason` (e.g. "The API shut down"). |
| `removed` | Not installable. Stitchy should warn people who have it and show `statusReason`. |

To moderate, a maintainer changes `status` (and `statusReason`) in a pull request. Listings are never deleted, so their ids are never reused. For a security or legal problem, a maintainer may also delete the listing's packages, which is allowed only once the listing is `removed`.

Report a problem extension by opening an issue, or privately by emailing [security@heystitchy.app](mailto:security@heystitchy.app).

## Branch protection (recommended)

- Require the **Validate** check and one maintainer approval before merging into `main`.
- Allow the Catalog workflow's `github-actions[bot]` to push `catalog.json` to `main`, or change that workflow to open a pull request instead.
