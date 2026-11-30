# Publishing FairX to PyPI

Publish the draft on the [GitHub Releases page][releases] once
**Prepare draft release** passes on `main`.

CI takes the version from the SDK, targets the checked commit, and attaches
the tested wheel and source distribution. Further successful builds of the
same version refresh the draft until you publish it.

Publishing locks the tag and assets. The **Publish to PyPI** workflow
rebuilds from the tag, checks both SHA-256 digests against the locked assets,
and signs and uploads the distributions to PyPI.

[releases]: https://github.com/fairx-forex/fairx-python/releases
