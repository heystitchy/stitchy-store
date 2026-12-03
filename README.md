# Stitchy Store

The community catalog of extensions for [Stitchy](https://github.com/kebabmario/stitchy), the Dynamic Island for macOS.

The Store is a plain GitHub repository. There is no server, database or build system: listings are JSON files, packages are the same `.stitchyext` files Stitchy exports, and a small Python script (standard library only) validates submissions and builds `catalog.json`. Stitchy reads that one file to show, install and update extensions.

## What an extension is

A Stitchy extension is data, not code: an optional HTTPS data source (JSON, RSS, Atom or XML), up to 12 extra sources, a tree of visual components and optional alert automations. It cannot run Swift, JavaScript or shell commands, read files or change settings. Tokens stay in the user's Keychain and are never exported. An imported extension always arrives turned off, with its automations off.

## Repository layout

```
stitchy-store/
├── catalog.json                 # generated: the machine-readable catalog Stitchy reads
├── store.json                   # categories, featured list, official authors, download base URL
├── extensions/
│   └── <id>/                    # one folder per extension; the folder name is its Store id
│       ├── listing.json         # Store metadata that is not in the package
│       ├── packages/
│       │   └── <version>.stitchyext   # Stitchy's own export file, one per version, never changed
│       ├── screenshots/         # optional real screenshots (PNG/JPEG)
│       └── author.png           # optional author image
├── tools/
│   ├── store.py                 # validate + build (Python 3 standard library)
│   └── test_store.py            # self-tests for the validator
├── docs/
│   ├── format.md                # package, listing and catalog formats
│   ├── review.md                # review, approval, moderation and removal
│   └── app-integration.md       # how Stitchy connects to the Store (planned)
├── CONTRIBUTING.md              # how to submit an extension
└── .github/
    ├── workflows/validate.yml   # runs the validator on every pull request
    ├── workflows/catalog.yml    # rebuilds catalog.json after a merge
    └── pull_request_template.md
```

## How the catalog works

1. Each `extensions/<id>/listing.json` holds only what the package cannot: the long description, author, categories, tags, status, screenshots, compatibility and the version history with SHA-256 checksums.
2. Everything already inside the package is read from it, never typed twice: the name, short description (`summary`), icon, component count and format version.
3. Permissions are derived from the package too. The listing must declare them, and the validator fails unless the declaration matches exactly what the package does.
4. `python3 tools/store.py build` combines both into `catalog.json`. After a merge, the Catalog workflow rebuilds it, so submission pull requests never edit or conflict on the shared file.

## Commands

```bash
python3 tools/store.py validate
```

```bash
python3 tools/store.py validate --base origin/main
```

```bash
python3 tools/store.py build
```

```bash
python3 -m unittest discover -s tools
```

`--base` also checks that published versions were not changed or deleted.

## Extensions

| Extension | Author | Version | Categories |
|---|---|---|---|
| [Space Launches](extensions/space-launches/listing.json) | kebab (official) | 1.0.0 | Science & Space |
| [Tech Radar](extensions/tech-radar/listing.json) | kebab (official) | 1.0.0 | News, Developer |

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). In short: make your extension in Stitchy, export it, add a folder with your package and a `listing.json`, and open a pull request. CI validates it, a maintainer reviews it, and once merged it appears in the catalog.

## Contact

- General: [hello@heystitchy.app](mailto:hello@heystitchy.app)
- Help with Stitchy or the Store: [support@heystitchy.app](mailto:support@heystitchy.app)
- Security reports, including harmful extensions: [security@heystitchy.app](mailto:security@heystitchy.app)
- Privacy questions: [privacy@heystitchy.app](mailto:privacy@heystitchy.app)

## License

The Store's tools are GPL-3.0-or-later, like Stitchy. The license for submitted extensions is not decided yet; until it is, each extension stays its author's work, shared for use in Stitchy.
