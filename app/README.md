# Maneki for iPhone

The phone app for Neko, in SwiftUI for iOS 16 and later. It shows:

- **Nodes**: every Whisker Neko hears or lists, with its last report,
  signal and firmware, and a warning when one goes quiet.
- **Firmware**: the releases on GitHub, what the newest would do to each
  node, a button to roll it out, and the rollout's progress.
- **Neko**: the listeners, the last backup, and Settings.

It is a client of Neko's API (`hub/README.md`, "API and Tailscale") and
keeps no data of its own beyond Neko's address.

## Connecting to Neko

The app reaches Neko only through Tailscale, at home and away:

1. Set up the API and `tailscale serve` on the Pi (`hub/README.md`), and
   allow your Tailscale login in `/etc/default/neko-api`.
2. Install Tailscale on the phone and sign in to the same account.
3. In the app, open **Neko → Settings** and enter Neko's Tailscale address,
   such as `neko-0.example.ts.net` (`tailscale serve status` on the Pi
   prints it). **Test connection** shows the login Neko sees.

Tailscale tells Neko who is asking, so the app has no password. If Neko
answers that there was no Tailscale login, the request did not come
through `tailscale serve`.

## Building

Needs Xcode 14.2 or later and [XcodeGen](https://github.com/yonaskolb/XcodeGen)
(`brew install xcodegen`). The Xcode project is generated from
`project.yml` and not committed:

```
cd app
xcodegen
open Maneki.xcodeproj
```

Run the tests from the command line with:

```
xcodebuild test -project Maneki.xcodeproj -scheme Maneki \
  -destination 'platform=iOS Simulator,name=iPhone 14'
```

CI does the same on every pull request that touches `app/`
(`.github/workflows/app.yml`).

To run it on a phone, set your team under Signing & Capabilities in
Xcode. Xcode installs only to phones whose iOS it knows, so Xcode 14.2
cannot install to iOS 17 or later; builds for those phones will come from
CI through TestFlight.

## Trying it in the simulator without Tailscale

The simulator uses the Mac's network. If the Mac is not on the tailnet,
`dev/proxy.py` reaches the API through an SSH tunnel and adds the header
that `tailscale serve` would:

```
ssh -N -L 8080:127.0.0.1:8080 neko-0.local &
app/dev/proxy.py --login you@example.com
```

Then set the app's address to `http://localhost:8081`. The login must be
one allowed on the Pi. The proxy acts as you for anything on the Mac that
can reach port 8081, so stop it when done. The app allows plain HTTP only
to local addresses (`NSAllowsLocalNetworking` in `project.yml`).

## Layout

| Path | Contents |
|---|---|
| `project.yml` | XcodeGen project: the app and its unit tests |
| `Maneki/Models.swift` | The API's JSON as Swift types |
| `Maneki/NekoClient.swift` | Requests to Neko, and their errors in words |
| `Maneki/AppModel.swift` | What the screens show, refreshed every 30 s, and every 5 s during a rollout |
| `Maneki/Formatting.swift` | Values, ages and states as text |
| `Maneki/Views/` | The screens |
| `ManekiTests/` | Unit tests, with sample answers in `Fixtures/` |
| `dev/proxy.py` | Development proxy, above |
