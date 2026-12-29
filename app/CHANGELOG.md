# App changelog

Newest first. The version is `MARKETING_VERSION` in `project.yml`.

## Unreleased

- Settings warns when Neko's address is an IP address or a short name,
  which `tailscale serve` cannot answer, and a failed secure connection
  says to use Neko's full Tailscale name instead of a generic network
  error (#66).
- Firmware: when no node needs the newest release, or a rollout is under
  way, a grey line says so instead of a roll-out button that did nothing
  (iOS 26 and later do not dim disabled list buttons). The button now
  says how many nodes it will update.
- Neko: the backup's result reads Succeeded or Failed, in colour, instead
  of systemd's word (`exit-code`); "Last" is now "Last run".
- Notifications from Neko: turn them on under Neko → Notifications; the
  app registers the phone with Neko and opens a tapped notification's
  node. Needs Push Notifications on the app ID and Neko's `neko-alert`
  with its APNs key.
- Nodes: each node's temperature limits, and its temperature in orange
  when outside them.
- An app icon, and builds through TestFlight (`app/README.md`). The bundle
  ID is now `com.kgills.maneki`.
- Firmware: a node already on the newest release shows a green tick
  instead of a send arrow.
- First version, for iOS 16 and later: the node list with each node's last
  report, signal and firmware; Neko's listeners and backup; the firmware
  releases, what the newest would do to each node, starting a rollout and
  following its progress. Reaches Neko through Tailscale; Neko's address is
  set in Settings.
