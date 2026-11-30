# Code, benchmark materials and recorded experiment data

- **Original implementation.** The project's own source code is released under the [MIT License](LICENSE).
- **Upstream.** The copy of Sierra Research's tau2-bench, and the upstream portions used by the simulator, retain Sierra Research's own copyright notice and [MIT license](third_party/tau2/LICENSE). The source commit, six pinned files, and adaptation details are identified in [third-party notices](THIRD_PARTY_NOTICES.md).
- **Recorded evidence.** Files under `docs/evidence/` and the corresponding embedded data in `docs/evidence-data.js` preserve experiment records, synthetic order data and model outputs. They are evaluation evidence, distinct from the original implementation. No exclusive ownership of third-party text or model outputs is claimed. [Reproduction notes](docs/reproduce.md) explain what can be recomputed without network access.

The [v4 manifest](MANIFEST.sha256.json) is the frozen historical hash list for the 78 payload files packaged before the public release. The manifest does not hash itself, this distribution note or the project's new MIT license. Keep these distinctions when comparing the published tree with v4.
