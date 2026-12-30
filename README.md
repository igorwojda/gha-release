# gha-release

Reusable GitHub Actions for computing the next semantic version and publishing a release.

| Action | What it does |
|---|---|
| [`next-version`](next-version/action.yml) | Finds the latest `vX.Y.Z` tag, bumps `patch`, `minor` or `major`, outputs the next version. Fails if that release or tag already exists. |
| [`publish`](publish/action.yml) | Creates the release and tag at a commit, uploads assets, optionally moves the major tag (`v1`) or marks it a pre-release. |
| [`dev-version`](dev-version/action.yml) | Computes a dev pre-release version `X.Y.(Z+1)-dev.N` from the latest stable tag and the commit count since it. Says when the release already exists for the commit. |
| [`prune-dev-releases`](prune-dev-releases/action.yml) | Keeps the newest dev pre-releases and deletes older ones with their tags. |
| [`promote`](promote/action.yml) | Verifies the published tag, records the required status and fast-forwards `main`. |

They are separate so build or test jobs can run between computing the version and publishing.

## Release on every merge to dev

```yaml
on:
  push:
    branches: [dev]

permissions:
  contents: write
  statuses: write

jobs:
  release:
    runs-on: ubuntu-24.04
    steps:
      - id: version
        uses: igorwojda/gha-release/next-version@v1
      - uses: igorwojda/gha-release/publish@v1
        with:
          tag: ${{ steps.version.outputs.tag }}
          move-major-tag: true # for GitHub Actions repos
      - uses: igorwojda/gha-release/promote@v1
        with:
          tag: ${{ steps.version.outputs.tag }}
```

Use `dev` as the default branch. Protect `main` against deletion, force pushes and
updates without the **Stable publication** status from GitHub Actions. Run
`promote` after publication succeeds. The action verifies the latest stable
GitHub release and the exact tag commit. Publishing a draft later with an App
or the GitHub UI needs a separate `release: published` handler. A release
created with the workflow token needs the explicit step above.

For repositories without a publisher, use `mode: manual` from a manual workflow
on `dev` with a new stable version. After a successful deployment, use
`mode: published` with `published-${{ github.sha }}`. Both modes create an
immutable tag. Use `mode: tagged` only after verifying an external publication
with an existing tag. Retry failed promotion with the same tag and commit.

## Manual release with a build in between

```yaml
on:
  workflow_dispatch:
    inputs:
      bump:
        type: choice
        options: [patch, minor, major]
      draft:
        type: boolean
      notes:
        type: string

jobs:
  version:
    runs-on: ubuntu-24.04
    outputs:
      tag: ${{ steps.version.outputs.tag }}
    steps:
      - id: version
        uses: igorwojda/gha-release/next-version@v1
        with:
          bump: ${{ inputs.bump }}

  build:
    needs: version
    uses: ./.github/workflows/build.yml

  release:
    needs: [version, build]
    runs-on: ubuntu-24.04
    permissions:
      contents: write
      statuses: write
    steps:
      - uses: actions/download-artifact@v8
      - uses: igorwojda/gha-release/publish@v1
        with:
          tag: ${{ needs.version.outputs.tag }}
          draft: ${{ inputs.draft }}
          notes: ${{ inputs.notes }}
          files: |
            dist/*.tar.gz
            dist/*.sha256
      - if: ${{ !inputs.draft }}
        uses: igorwojda/gha-release/promote@v1
        with:
          tag: ${{ needs.version.outputs.tag }}
```

## Dev release on every merge

Each merge to `dev` publishes a pre-release `vX.Y.(Z+1)-dev.N`: `vX.Y.Z` is the latest stable tag and `N` the number of commits since it, so dev releases sort in semver (`1.2.1-dev.5 < 1.2.1-dev.12 < 1.2.1`). They are never marked latest, so `releases/latest` stays on the last stable release. A repo without a stable tag gets `0.0.0-dev.<run number>`.

```yaml
on:
  push:
    branches: [dev]

concurrency:
  group: dev-release
  cancel-in-progress: false

jobs:
  version:
    runs-on: ubuntu-24.04
    outputs:
      tag: ${{ steps.version.outputs.tag }}
      full-version: ${{ steps.version.outputs.full-version }}
      exists: ${{ steps.version.outputs.exists }}
    steps:
      - id: version
        uses: igorwojda/gha-release/dev-version@v1

  build:
    needs: version
    if: needs.version.outputs.exists != 'true'
    runs-on: ubuntu-24.04
    permissions:
      contents: write
    steps:
      - uses: actions/checkout@v7
      - run: ./build.sh "${{ needs.version.outputs.full-version }}" # 1.2.1-dev.5+3f9c2a1
      # Publish from the job that built the asset: no artifact upload and
      # download between jobs, one transfer per dev release.
      - uses: igorwojda/gha-release/publish@v1
        with:
          tag: ${{ needs.version.outputs.tag }} # v1.2.1-dev.5
          prerelease: true
          files: dist/*.zip

  prune:
    needs: build
    runs-on: ubuntu-24.04
    permissions:
      contents: write
    steps:
      - uses: igorwojda/gha-release/prune-dev-releases@v1
        with:
          keep: 10
```

When the build lives in a reusable workflow, give it a `release-tag` input and run `publish` as its last step when the input is set (Voice Maestro and Runner Forge `build-app.yml`); the calling job sets `permissions: contents: write`.

## Inputs and outputs

### `next-version`

| Input | Default | Description |
|---|---|---|
| `bump` | `patch` | `patch`, `minor` or `major` |
| `initial-version` | `1.0.0` | Version when no `vX.Y.Z` tag exists |
| `token` | `github.token` | Reads tags and releases |

Outputs: `version` (`1.4.0`), `tag` (`v1.4.0`), `previous-tag` (empty on first release).

### `publish`

| Input | Default | Description |
|---|---|---|
| `tag` | required | Tag to create, e.g. `v1.4.0` |
| `target` | `github.sha` | Commit the tag points to |
| `draft` | `false` | Create an unpublished draft |
| `prerelease` | `false` | Mark as pre-release and never as latest (skips `move-major-tag`) |
| `notes` | empty | Markdown notes; empty generates them from commits |
| `files` | empty | Asset paths or globs, one per line; a line matching nothing fails |
| `move-major-tag` | `false` | Point `v1` at `target` (skipped for drafts and pre-releases) |
| `token` | `github.token` | Needs `contents: write` |

Outputs: `url`, `major-tag`.

### `dev-version`

| Input | Default | Description |
|---|---|---|
| `sha` | `github.sha` | Commit the dev release is built from |
| `build-id` | first 7 characters of `sha` | Build metadata after `+` in `full-version` |
| `token` | `github.token` | Reads tags, commits and releases |

Outputs: `version` (`1.2.1-dev.5`), `tag` (`v1.2.1-dev.5`), `full-version` (`1.2.1-dev.5+3f9c2a1`), `base-tag` (`v1.2.0`, empty without a stable tag), `exists` (`true` when `tag` already exists at `sha`, for example a re-run: skip publishing). Fails when `tag` exists at another commit.

### `prune-dev-releases`

| Input | Default | Description |
|---|---|---|
| `keep` | `10` | Newest dev releases (`vX.Y.Z-dev.N`, by semver) to keep |
| `token` | `github.token` | Needs `contents: write` |

Deletes older dev pre-releases with their tags. Stable releases and other pre-releases are never touched. Output: `deleted` (space-separated tags).

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
