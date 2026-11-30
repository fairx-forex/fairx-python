# Publishing FairX to PyPI

## First release

Create a GitHub Actions environment named `pypi` in
`fairx-forex/fairx-python`. In the publishing settings of the FairX
maintainer's PyPI account, add a pending GitHub trusted publisher with these
values.

| Field | Value |
| --- | --- |
| PyPI project | `fairx` |
| GitHub owner | `fairx-forex` |
| Repository | `fairx-python` |
| Workflow filename | `release.yaml` |
| Environment | `pypi` |

PyPI creates the project on the first successful upload. If the project
already belongs to FairX, add the publisher in its project settings instead.
[PyPI trusted publishing guide](https://docs.pypi.org/trusted-publishers/)

## Each release

1. Check the version with `uv version --short`. For a new version, run
   `uv version <version>` and commit the updated manifest and lockfile.
2. Once the release commit is on `main`, publish a GitHub Release for that
   commit with a `v`-prefixed tag matching the package version, such as
   `v0.1.0`. A published GitHub prerelease also uploads to PyPI, so use a
   prerelease package version such as `0.2.0rc1` for a release candidate.
3. Follow the **Publish to PyPI** workflow. It reruns CI on the release
   tag, checks the tag against the package version, and uploads the tested
   wheel and source distribution using GitHub's short-lived identity.
4. Confirm both files appear on the
   [FairX project page](https://pypi.org/project/fairx/#files).
