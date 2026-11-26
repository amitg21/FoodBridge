# foodbridge
An intelligent food surplus redistribution platform.

## Run the mobile app on Windows

The welcome screen uses Expo SDK 58, React Native, TypeScript and Expo Router. The initial device test uses the SDK 58 version of [Expo Go for Android](https://expo.dev/go?device=true&platform=android&sdkVersion=58) on a physical Android 13 phone.

1. Connect the Windows PC and phone to the same trusted Wi-Fi network. Install or update Expo Go on the phone using the link above.
2. From the repository root in PowerShell, install the locked dependencies and start Metro.

   ```powershell
   cd mobile
   npm ci
   npm start
   ```

3. In Expo Go, tap **Scan QR code** and scan the QR code shown in PowerShell. Confirm the screen shows **FoodBridge** and **Bridging surplus and need.**

If Expo Go prompts for sign-in, run `npx expo login` from `mobile/` and sign in to the same Expo account on the phone. If the phone cannot reach Metro, confirm both devices are on the same local network. If Windows prompts for firewall access for Node.js, allow it on the trusted private network only.

Run the initial checks from `mobile/`.

```powershell
npm run typecheck
npm run lint
```

Future integrations that need native code outside Expo Go will use a custom Android development build on the physical phone. The initial Expo Go launch only needs Node.js, npm and the phone. See the [technical architecture](docs/ARCHITECTURE.md) for the planned backend and native workflows.
