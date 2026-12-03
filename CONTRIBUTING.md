# Submitting an extension

Thanks for sharing your work. This page covers what a submission needs, how it is checked and how it gets approved.

## Before you start

- Build and test your extension in Stitchy (Settings → Extensions). It must work with no token, or clearly say in its description which API key the user needs to add.
- Use only public HTTPS APIs and feeds you are allowed to use, and respect their terms and rate limits.
- Submit only your own work, or work you have permission to share.

## 1. Export the package

In Stitchy, open Settings → Extensions, click the menu next to your extension and choose **Export…** to save a `.stitchyext` file. Do not edit the file by hand: the Store distributes exactly what Stitchy exports.

Stitchy's export already removes secrets: tokens stay in your Keychain, and values of headers or query parameters with names such as `key`, `token`, `secret` or `auth` are blanked, as are user names and passwords in addresses. Still check the file for anything personal before you submit. CI rejects anything that looks like a token, an email address or a local file path.

## 2. Add your folder

Pick an id: lowercase letters, digits and hyphens, at most 40 characters, usually your extension's name (`space-launches`). It never changes once published.

```
extensions/<id>/
├── listing.json
├── packages/1.0.0.stitchyext
├── screenshots/        (optional)
└── author.png          (optional)
```

Nothing else may be in the folder.

## 3. Write `listing.json`

```json
{
  "id": "my-extension",
  "description": "What it shows, where the data comes from, and anything the user must set up.",
  "author": { "name": "Your Name", "github": "your-github-name" },
  "categories": ["news"],
  "tags": ["example"],
  "status": "published",
  "permissions": { "network": ["api.example.com"], "credentials": "none", "alerts": "none", "openLinks": false, "remoteImages": false },
  "screenshots": [],
  "versions": [
    { "version": "1.0.0", "date": "2026-12-03", "notes": "First release.", "stitchy": { "min": "1.3.0" }, "sha256": "…" }
  ]
}
```

Do not repeat what the package already contains. The name, short description and icon come from the extension itself (name, summary and icon in Stitchy's editor). Change them there and export again.

Field by field:

- **description**: 20–4000 characters of plain text. Say what the extension shows, which services it uses and whether it needs an API key.
- **author**: `name` (shown in Stitchy), `github` (your GitHub user name; it should match the account opening the pull request), optional `url` (https) and optional `image` (`author.png` in your folder).
- **categories**: 1–3 ids from [`store.json`](store.json). **tags**: up to 10 lowercase words with hyphens.
- **status**: `published` for a new submission. See [docs/review.md](docs/review.md) for the other statuses.
- **official**: leave it out. It is reserved for the Stitchy team.
- **sha256**: run `shasum -a 256 packages/1.0.0.stitchyext`, or run the validator and copy the value it reports.

The full format is in [docs/format.md](docs/format.md).

## Naming

- The extension's name (set in Stitchy) is 1–60 characters, has no leading or trailing spaces and is unique in the Store. Names that differ only in case, spaces or punctuation count as the same.
- Do not use another product's name or logo as if it were official. "Hacker News reader" is fine, "Hacker News" alone is not.

## Versioning

- Versions are `MAJOR.MINOR.PATCH`. Bump PATCH for fixes, MINOR for new features, MAJOR for changes that need the user to set something up again.
- Each version is a new file, `packages/<version>.stitchyext`, and a new entry at the end of `versions`. Versions only go up.
- Published packages and their `versions` entries never change. To fix something, publish a new version. CI enforces this.

## Compatibility

`stitchy.min` is the oldest Stitchy version the package works with. It must be at least the first release that reads the package's format: format 2 (current) needs Stitchy 1.3.0. Add `stitchy.max` only if a later Stitchy release breaks your extension.

## Permissions

The validator works out what your package does and you declare the same values, so users see exactly what they install:

| Permission | Meaning | Derived from |
|---|---|---|
| `network` | Hosts the extension fetches data from | Hosts of the data source and extra sources |
| `credentials` | `none`, or the token type the user must add (`bearer`, `apiKeyHeader`, `apiKeyQuery`) | Auth of the first data source |
| `alerts` | `none`, `island`, or `islandAndNotification` (also posts a macOS notification) | Automations |
| `openLinks` | Can open https links in the browser when clicked | Buttons and components with a link |
| `remoteImages` | Shows images loaded over https from the data | Image components |

If the declaration is wrong, CI prints the exact block to paste.

## Screenshots

Optional, at most 6, PNG or JPEG, at most 2 MB each, in `screenshots/`, listed in order in `screenshots`. Only real captures of your extension running in Stitchy. Crop to the island. Do not show personal data.

## Validate locally

```bash
python3 tools/store.py validate --base origin/main
```

This is the same check CI runs. It never runs anything from a package.

## Open the pull request

One extension per pull request. Do not edit `catalog.json`: it is rebuilt after merge. Fill in the pull request template.

What happens next is described in [docs/review.md](docs/review.md).
