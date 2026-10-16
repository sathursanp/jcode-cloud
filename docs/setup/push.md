# Push notifications

The API sends iOS pushes through Apple Push Notification service (APNs). It needs an APNs auth key from the Apple Developer account that signs the app:

1. In Certificates, Identifiers & Profiles, enable **Push Notifications** for the app ID (`com.jcode.cloud` by default).
2. Under Keys, create a key with **Apple Push Notifications service (APNs)** and download the `.p8` file. Note its Key ID and your Team ID.
3. Copy the `.p8` to the server (for example `~/.jcode/AuthKey_<KEYID>.p8`, mode 600) and set:

| Variable | `[push]` key in `config.toml` | Meaning |
|---|---|---|
| `JCODE_APNS_KEY_PATH` | `apns_key_path` | Path to the `.p8` key |
| `JCODE_APNS_KEY_ID` | `apns_key_id` | The key's ID |
| `JCODE_APNS_TEAM_ID` | `apns_team_id` | Your Apple Team ID |
| `JCODE_APNS_TOPIC` | `apns_topic` | App bundle ID, default `com.jcode.cloud` |
| `JCODE_PUSH_DEVICES_PATH` | | Registered devices, default `~/.jcode/push-devices.json` |

Without a key, push is off and the iOS Settings screen says so. Turn events need the `turn_end` hook (`scripts/jcode-turn-end-all.sh`). "Turn finished" is not sent while a goal is running; the goal's own result is. Stopped and crashed sessions are found by a watcher that checks every 15 s. Routes: `GET /push/status`, `POST /push/devices`, `DELETE /push/devices/{token}`.
