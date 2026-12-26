# midori-ios-build

Build and test runner for a private app repository, on GitHub's free macOS runners.

- **IPA** (`ipa.yml`): builds the app and publishes the IPA to the private repository's Releases.
- **Simulator test** (`test.yml`): builds a branch for the iOS Simulator and runs its checks. ROMs come from midori-server with the test account (`ci/fetch-roms.py`). `kit_tests` also runs the MidoriKit unit tests in a second job.

Both run only by hand (`workflow_dispatch`). The source is checked out at run time with a read-only deploy key
and is never stored here. The build and test steps themselves are read from that checkout (`ci/run-step.rb`).
Nothing is uploaded as an artifact, and build output stays on the runner: a failed build prints only the file
names and lines where errors are. Compiler caches are kept in the Actions cache so unchanged code is not compiled
again: the simulator engine's archives and ccache, the device engine's ccache (built without the score key, which is
compiled afterwards with caching off) and Xcode's compilation cache for the IPA. They hold compiled midori-ios code,
never its source, the score key, the TJ hosts or the update address; workflows of this repository can restore them.
`sim_log_key` / `kit_log_key` (a base64 PEM public key) print the simulator logs or the unit tests' failures
encrypted to it, for failures the public log does not explain.
