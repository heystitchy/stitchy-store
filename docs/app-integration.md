# Connecting Stitchy to the Store (planned)

Nothing here is built in Stitchy yet. This describes how the app can use the Store without new formats or servers.

## Browsing and installing

1. Fetch `https://raw.githubusercontent.com/heystitchy/stitchy-store/main/catalog.json`. Cache it and use `ETag` / `If-None-Match` so refreshes are cheap.
2. Ignore catalogs with a `schemaVersion` the app does not know, and ignore unknown fields.
3. Show listings with `status: published`. Hide those whose `stitchy.min` is newer than the running app (or `stitchy.max` older), and show "Update Stitchy" instead.
4. Search by `name`, `summary`, `description` and `tags`; filter by `categories`; build Featured from `featured`, New from `published` and Updated from `updated`.
5. Show `permissions` before install: the hosts it contacts, whether it needs a token, whether it can post notifications, open links or load remote images.
6. To install, download `download.url`, check its size and that its SHA-256 equals `download.sha256`, then pass the bytes to `ExtensionShare.importData` and `ExtensionStore.add(imported:)`, exactly like importing a file. The extension arrives off, with automations off. If it needs a token, ask for it and store it with `ExtensionSecrets`.

## Updates

`importData` gives every import a new local id, so the app has to remember where an installed extension came from. Store `{storeID, version, sha256}` per installed extension (for example in a small `store-installs.json` next to `extensions.json`). When the catalog shows a newer `version`, offer the update. Applying it means importing the new package and carrying over the user's enabled state, token and automation switches. Because users may have edited their copy, ask before replacing it.

For `deprecated` and `removed` listings, show `statusReason` next to installed copies.

## Submit an Extension

Planned flow, in Stitchy → Settings → Store → **Submit an Extension**:

1. Pick one of your local extensions, enabled or disabled.
2. Enter author info: name, GitHub user name, optional website and image. Pick categories and tags, write the description, and optionally add screenshots captured from the island.
3. Stitchy prepares the submission: exports the package with `ExtensionShare.exportData` (so tokens and secret values are already gone), computes the SHA-256, derives the permissions, and writes `extensions/<id>/listing.json` and `packages/<version>.stitchyext`. For an update, it adds the next version instead.
4. Stitchy opens a pull request against `heystitchy/stitchy-store`, either through the user's GitHub account (OAuth device flow; fork, branch, commit, PR) or by opening GitHub's "new file" pages in the browser with the files ready to drop in.
5. CI runs the validator. If it fails, Stitchy shows the messages, which name the exact field.
6. The owner reviews and merges.
7. The Catalog workflow rebuilds `catalog.json`, and the extension appears in everyone's Store.

The validator is the single source of truth. The app should run the same checks before opening a pull request (or at least derive permissions the same way) so contributors are not surprised by CI.

## Still to decide

- Which GitHub sign-in method the app uses for submissions, and whether it needs a GitHub App or OAuth App.
- Whether install counts are wanted. A static repository cannot count installs; that would need an opt-in endpoint or GitHub release download counts.
- The license that applies to submitted extensions (see the License section of the README).
