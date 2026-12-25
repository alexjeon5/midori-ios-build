# midori-ios-build

Build and test runner for a private app repository, on GitHub's free macOS runners.

- **IPA** (`ipa.yml`): builds the app and publishes the IPA to the private repository's Releases.
- **Simulator test** (`test.yml`): builds a branch for the iOS Simulator and runs its checks. ROMs come from midori-server with the test account (`ci/fetch-roms.py`). `kit_tests` also runs the MidoriKit unit tests in a second job.

Both run only by hand (`workflow_dispatch`). The source is checked out at run time with a read-only deploy key
and is never stored here. The build and test steps themselves are read from that checkout (`ci/run-step.rb`).
Nothing is uploaded as an artifact or cached, and build output stays on the runner: a failed build prints only
the file names and lines where errors are.
