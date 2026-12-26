# Maneki for iPhone

The phone app for Neko, in SwiftUI for iOS 16 and later. It shows:

- **Nodes**: every Whisker Neko hears or lists, with its last report,
  signal and firmware, its temperature limits, and a warning when one goes
  quiet.
- **Firmware**: the releases on GitHub, what the newest would do to each
  node, a button to roll it out, and the rollout's progress.
- **Neko**: the listeners, the last backup, notifications, and Settings.
- **Notifications** from Neko (`hub/README.md`, "Alerts"): a node outside
  its temperature limits, quiet, or with a low battery, and Neko's own
  restarts. Tapping one opens its node.

It is a client of Neko's API (`hub/README.md`, "API and Tailscale") and
keeps no data of its own beyond Neko's address.

## Notifications

Turn them on under **Neko → Notifications**. The app then asks iOS for
permission and gives Neko this phone's push token
(`POST /api/v1/devices`). It does that again each time it opens, since the
token can change, and after Neko's address changes. Builds from Xcode get
tokens for Apple's sandbox, TestFlight builds production ones; the app
tells Neko which.

Needs, once: Push Notifications ticked on the app ID `com.kgills.maneki`
in the developer account, before the next TestFlight build (the
entitlement is in `project.yml`), and the APNs key on Neko
(`hub/README.md`, "Alerts"). The simulator on macOS 12 cannot get a push
token; the section then shows the error.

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

To run it on a phone from Xcode, set your team under Signing &
Capabilities. Xcode installs only to phones whose iOS it knows, so an old
Xcode cannot install to a current iPhone; use TestFlight, below.

## TestFlight

`.github/workflows/testflight.yml` builds the app with the runner's newest
Xcode, signs it and uploads it to TestFlight. Run it from GitHub: Actions →
TestFlight → Run workflow. The build number is the run number, so each
upload is higher than the last; the version is `MARKETING_VERSION` in
`project.yml`. Apple takes 10 to 30 minutes to process a build, then it
appears in the TestFlight app on testers' phones.

Set up once, with an Apple Developer Program membership:

1. Register the bundle ID `com.kgills.maneki` (developer.apple.com →
   Certificates, Identifiers & Profiles → Identifiers), then create the
   app in App Store Connect with it.
2. Create an App Store Connect API key (Users and Access → Integrations →
   Team Keys) with the Admin role, so Xcode may create the distribution
   certificate and profile. Download the `.p8`; Apple offers it once.
3. Store it in GitHub, from the repository folder:

   ```
   gh secret set ASC_KEY_ID
   gh secret set ASC_ISSUER_ID
   gh secret set ASC_KEY_P8 < AuthKey_XXXXXXXXXX.p8
   gh variable set APPLE_TEAM_ID --body <Team ID from Membership details>
   ```

4. In App Store Connect → TestFlight, add testers. Members of your team
   (Internal Testing) get builds as soon as they are processed; others
   (External Testing) need Apple's beta review of the first build. A
   build expires after 90 days.

The app icon is drawn by `dev/make_icon.swift`.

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
| `Maneki/Notifications.swift` | Permission, the push token for Neko, opening a tapped notification's node |
| `Maneki/Views/` | The screens |
| `ManekiTests/` | Unit tests, with sample answers in `Fixtures/` |
| `dev/proxy.py` | Development proxy, above |
| `dev/make_icon.swift` | Draws the app icon |
