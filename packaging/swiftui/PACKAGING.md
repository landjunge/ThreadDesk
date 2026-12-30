# ThreadDesk macOS packages

Start with a clean checkout of the accepted source and Python 3.12 with
`pip install -e '.[dev,ui,desktop]' pyinstaller`. Keep output outside the checkout.
Run the Intel recipe as the normal user in the assigned local iMac slot.

    bash packaging/swiftui/package.sh "$HOME/td-intel-$(git rev-parse --short HEAD)"

For Apple Silicon dispatch **ThreadDesk Apple Silicon PKG** on GitHub at the same
source. The workflow retains one PKG and two evidence files. It never publishes.
Both paths check the native SwiftUI client and server, package location, ownership,
permissions, expanded payload, ad-hoc app signature, license and server self-test.
The package itself is unsigned. No installer scripts or user profiles are bundled.

Before publication install on a dedicated test Mac or isolated test volume.
Check fresh installation and update with a synthetic existing profile. As a normal
user verify that the sole installed app is /Applications/ThreadDesk.app, open it,
confirm the correct profile and bundled server, quit and verify the profile
survives. Retain the previous application separately for rollback. Record the
tested SHA-256 and exact commit independently for each architecture.

For an approved release use its existing matching Git tag, a directory containing
only the three verified files and the digest from the acceptance record.

    python scripts/publish_macos_pkg.py DIRECTORY --chip Intel --commit COMMIT --accepted-sha256 DIGEST

Use `AppleSilicon` for the ARM package. The uploader never overwrites an asset.
If a transfer is interrupted, reconcile the uploaded files before proceeding.
The README updater checks the public download against GitHub's SHA-256 and size.
Check both language versions after publication. Retain the fallback for any
architecture still awaiting release.

For a previously accepted local Intel bundle, pass the absolute app path, its
embedded source SHA and an independently recorded content fingerprint after the
output directory. Compute the fingerprint with
`python scripts/verify_macos_pkg.py --fingerprint ROOT` on a verified reference
directory containing only ThreadDesk.app with the required modes. The receipt
separates the application commit from the packaging recipe. A release tag may
also point to the exact same Git tree via a merge commit.

For Apple Silicon 0.2.2 only, select `reuse_022` in the manual GitHub workflow.
It checks the release tag, exact public archive digest before extraction, product
sources, embedded commit and signature. Only the PKG and its evidence leave the
runner. The default remains a clean native build of the dispatched revision.
