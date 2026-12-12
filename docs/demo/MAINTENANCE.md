# Demo maintenance

- **Regenerate:** follow the [recording guide](RECORDING_GUIDE.md) to regenerate the current walkthrough from an isolated Docker deployment. To regenerate the static replay snapshot separately, run `OPSMIND_DEMO_SNAPSHOT="$PWD/infrastructure/demo/snapshot.json" bash scripts/record_demo.sh` with the legacy lightweight capture profile.
- **Check:** run `bash scripts/test_demo.sh` after refreshing the snapshot. Review the video for credentials or personal data, and confirm the transcript matches it.
- **Publish:** deploy the static allowlist and upload the reviewed video asset only on authorized accounts. Add verified destinations to the README after a fresh browser check. Remove links when a destination is withdrawn.
- **Cost and uptime:** monitor the hosting project's published limits and avoid enabling build functions or metered services for this replay. A static publish has no application secrets to rotate. Follow the hosting provider's account credential rotation workflow if access changes.
- **Reset or disable:** the Reset view button clears only local playback state. Replace or withdraw the published static snapshot to reset public content. Disable the hosting project and remove its README link to retire the demo.
