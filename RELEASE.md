# Nor282 release checklist

Use a copy of this checklist for each candidate. Record the Git commit,
integration version, Home Assistant version, test date and tester. Record
any failures or skipped checks before deciding whether to publish.

## Alpha 2 release notes

Nor282 (Community) now follows your instrument when its IP address changes.
It tries the last known address first, then searches the local network for
the same serial number. Existing devices, entities and automations stay
in place. No reconfiguration is needed on networks that allow discovery.

If UDP broadcasts cannot reach the instrument, use **Reconfigure** to enter
the new IPv4 address. Interrupted commands and playback are never replayed.

Requires Home Assistant 2026.12.0 or newer. Update through Marketplace with
**Include pre-releases** enabled, then restart Home Assistant. Start with
power monitoring. Playback can unmute the output.

Automated tests cover address changes and reuse of the old IP by another
instrument. A physical DHCP change still needs testing.

## Before the first release

- [ ] Confirm the GitHub repository URL, documentation link, issue tracker
  and maintainer in `custom_components/nor282/manifest.json`. Enable Issues,
  add a repository description and topics, and check GitHub Actions is enabled.
- [ ] Confirm permission to redistribute the product photo in the public
  repository and downloads before making either public. The integration's
  MIT license excludes the photo and the separately installed Python client.
- [ ] Verify that Marketplace can install the public GitHub repository using
  **Settings → Marketplace → Add from link**.

## Public API review

Check device interactions against `API.md` and `README.md` in the pinned client’s
[PyPI source distribution](https://pypi.org/project/norsonic-nor282/0.1.1/#files).
The reference for integration 0.1.0a2 is client 0.1.1.

| Integration feature | Public interface to check |
| --- | --- |
| Discovery and session | `discover`, `Client` context manager, `get_identity`, `keep_alive`, connection modes and errors |
| Power monitoring | `get_battery_status` supplies `BatteryLevel` and `OnMains` directly |
| Generator | `get_source`, `set_source`, `get_eq`, `set_eq`, source names, presets and band table |
| Output | `get_level`, `set_level`, `get_mute`, `set_mute` |
| WAV and TTS | `upload_playback_file`, `start_playback`, `stop_playback`, WAV format and disconnect behavior |

Polling, session duration, initial volume, file size limits and estimated
playback completion are integration choices. Keep transport details in the
Python client. Repeat the review when changing device interactions or the
client version.

## Candidate checks

- [ ] Set the integration version in `custom_components/nor282/manifest.json`.
  Keep the Python API dependency pinned to the same published version in the
  manifest and `requirements-dev.txt`. The API has its own release cycle.
- [ ] Run the [development checks](README.md#development). Build the manual
  installer with `python3.14 scripts/build_release.py --tag v0.1.0a2`, substituting
  the planned tag. Inspect the ZIP. Its top-level directory is `custom_components`.
  Verify that `nor282/NOTICE` includes the MIT license, independent project
  statement and exclusions, and that the client is installed separately.
- [ ] Push the candidate branch and check **Marketplace validation** and
  **Integration tests** on the candidate commit. Review the HACS Action and
  Hassfest results separately. Fix failures before tagging.

## Manual checks on a test instrument

Use a dedicated test installation and an instrument that can be taken out of
service. Start muted with the source set to Off. Save any settings or files
you need before playback tests. Use a suitable test load and a low output level
for audio checks. Restore the original setup at the end.

- [ ] **Installation.** On a clean Home Assistant instance install the candidate
  using Marketplace. Restart and confirm the brand image, setup form and
  automatic Python dependency installation. For a first release, test the
  default branch at the candidate commit. Check the manual ZIP separately.
- [ ] **Discovery.** Leave the host blank, select the instrument and confirm
  its serial number. Also try direct IPv4 setup. Verify that a duplicate
  entry and a different instrument during reconfiguration are rejected.
- [ ] **Address changes.** Change the instrument's DHCP lease on the test LAN.
  Confirm the next idle poll finds the same serial at the new address, keeps
  entity IDs and retains the address across a restart. Verify that a different
  instrument at the previous address never receives a control command.
- [ ] **Monitoring.** Compare battery level and mains status with the
  instrument through two 30-second polls. Verify that monitoring leaves mute,
  source and level unchanged. Confirm a busy controller is left alone.
- [ ] **Generator.** Reconfigure for controls. Verify both power entities
  remain available. While muted, change the level, source, EQ preset, sine
  frequency and noise bandwidth. Check the applied values on the instrument.
  Exercise `nor282.set_signal`. Verify mute, then return the source to Off.
- [ ] **Session.** Press Connect. Confirm the session survives 30 seconds,
  closes after about 60 seconds of inactivity and can be released manually.
  Interrupt the test device's network connection. Check that entities become
  unavailable and recover after reconnecting without replaying commands.
- [ ] **Playback.** Select WiFi audio and the playback profile. Play a local
  WAV longer than 60 seconds. Confirm playback continues past idle timeout,
  then stops and releases the session. Test volume, mute, manual stop and a
  short `tts.speak` announcement. Check that stopping during upload prevents
  delayed playback.
- [ ] **Lifecycle.** Restart Home Assistant. Confirm stable entity IDs, no
  unexpected playback and no duplicate devices. For upgrades, check that
  existing settings and automations still work. Remove the integration and
  confirm another controller can connect. Review the logs for errors.

## Public testing

Keep the repository public and run the branch checks before tagging. Anyone
can read the code and tags. Before the first published release, Marketplace
can install the default branch directly from a repository link.

For an alpha use `0.1.0a2` in the manifest and tag `v0.1.0a2`. For a beta use
`0.1.0b1` and `v0.1.0b1`. Increment the suffix for each new test build.
The workflow marks these drafts as pre-releases. Only people with push access
can see a draft. Check **This is a pre-release** before publishing it for testers.

Testers can pick the published build with **Install another version** or opt
into updates with **Include pre-releases** in the [Marketplace repository menu](https://contributors.home-assistant.io/marketplace/guides/releases/#pre-releases).
For the stable release, set the manifest to `0.1.0`, rerun checks and create a new
`v0.1.0` tag. Keep the earlier test tags intact.

## Draft and publish

1. Tag the tested commit using `v` followed by the manifest version. For
   example, run `git tag v0.1.0a2 <tested-commit>` and `git push origin v0.1.0a2`.
2. The tag runs both workflows again. When they pass, **Prepare draft release**
   attaches the tested ZIP to a draft GitHub release. A failed run creates
   no published release. Review the run and resolve errors before proceeding.
3. Check the tag, notes and attached ZIP. For this alpha, use the
   [Alpha 2 release notes](#alpha-2-release-notes) above. Publish the draft manually when ready.
4. Confirm Marketplace offers the published version and that download,
   install and restart succeed. For first-time catalog inclusion follow the
   [submission instructions](https://www.hacs.xyz/docs/publish/include/).
