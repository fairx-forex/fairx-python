# Publishing FairX to PyPI

1. Check the version with `uv version --short`. For a new version, run
   `uv version <version>` and commit the updated manifest and lockfile.
2. Download the `python-distributions` artefact from the successful CI run
   for the release commit on `main`. Unzip it to get the wheel and source
   distribution.
3. Draft a GitHub Release targeting that commit with the matching tag
   (for example, `v0.1.0`). Attach both files to the draft, then publish
   it. GitHub locks the tag and attachments when you publish. For a release
   candidate, use a prerelease package version such as `0.2.0rc1`.
4. Follow **Publish to PyPI**. CI rebuilds from the tag and checks both
   SHA-256 digests against the immutable release assets. The publisher signs
   and uploads the checked distributions to PyPI.
5. Confirm both files appear on the
   [FairX project page](https://pypi.org/project/fairx/#files).
