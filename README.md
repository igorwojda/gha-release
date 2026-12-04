# gha-release

Reusable GitHub Actions for computing the next semantic version and publishing a release.

| Action | What it does |
|---|---|
| [`next-version`](next-version/action.yml) | Finds the latest `vX.Y.Z` tag, bumps `patch`, `minor` or `major`, outputs the next version. Fails if that release or tag already exists. |
| [`publish`](publish/action.yml) | Creates the release and tag at a commit, uploads assets, optionally moves the major tag (`v1`). |

They are separate so build or test jobs can run between computing the version and publishing.

## Release on every merge to main

```yaml
on:
  push:
    branches: [main]

permissions:
  contents: write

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
```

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
```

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
| `notes` | empty | Markdown notes; empty generates them from commits |
| `files` | empty | Asset paths or globs, one per line; a line matching nothing fails |
| `move-major-tag` | `false` | Point `v1` at `target` (skipped for drafts) |
| `token` | `github.token` | Needs `contents: write` |

Outputs: `url`, `major-tag`.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
