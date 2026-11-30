# Publishing FairX to PyPI

## Choose the version

Run `uv version --short` from the SDK repository root to see the current
version. Bump it once per intended release.

| Release | Command | Example result from `0.1.0` |
| --- | --- | --- |
| Bug fix | `uv version --bump patch` | `0.1.1` |
| New feature | `uv version --bump minor` | `0.2.0` |
| Release candidate | `uv version 0.2.0rc1` | `0.2.0rc1` |

Commit `pyproject.toml` and `uv.lock` together in the same PR and merge it
to `main`. Leave tag and release creation to the workflow.

## Publish the draft

CI takes the version from the SDK, targets the checked commit, and attaches
the tested wheel and source distribution. Further successful builds of the
same version refresh the draft until you publish it.

When CI moves the draft to a newer commit, it merges GitHub's updated
release notes with any edits you've made. If both change the same passage,
CI keeps your wording there, applies the other changes, and flags the
overlap in **Prepare draft release** for you to review before publishing.

Once **Prepare draft release** passes on `main`, publish the prepared draft
on the [GitHub Releases page][releases]. GitHub locks the tag and assets.
The **Publish to PyPI** workflow
rebuilds from the tag, checks both SHA-256 digests against the locked assets,
and signs and uploads the distributions to PyPI.

[releases]: https://github.com/fairx-forex/fairx-python/releases
