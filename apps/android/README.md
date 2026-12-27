# Aura Android Companion (Placeholder)

Deferred to **Phase 6**. Do not add Android SDK dependencies or network listeners here yet.

Planned requirements:
- Explicit QR code pairing with mTLS / per-device asymmetric keypair (Android Keystore).
- Scoped permissions and instant one-click revocation from Windows desktop.
- No export of PC cloud API keys to mobile devices.
- No Tier 3 destructive approvals solely from mobile.
- Minimal-permission manifest configuration (`allowBackup="false"`, `usesCleartextTraffic="false"` in release builds).
