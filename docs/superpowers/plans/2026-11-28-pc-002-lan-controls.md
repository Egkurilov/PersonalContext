# PC-002 LAN Controls Implementation Plan

**Goal:** Let a local signed-in owner configure and explicitly operate the existing private HTTPS listener.

**Architecture:** A local-only React section calls the existing owner/CSRF protected config, firewall, start and stop APIs. The server continues to validate the selected physical subnet, TLS files, trust, firewall and revision; the UI never enables collection or starts a listener automatically. The encrypted-key passphrase stays in an uncontrolled password input and is cleared before the request is awaited.

**Tech Stack:** React, TypeScript, FastAPI, Windows HTTPS listener.

### Task: Owner LAN controls

**Files:** Create `frontend/src/PrivateNetwork.tsx`, `frontend/src/PrivateNetworkForm.tsx`, `frontend/src/privateNetworkApi.ts`; modify `frontend/src/OwnerAccess.tsx`, `frontend/src/style.css`, `docs/security/pc-002-listener-lifecycle.md`.

- [x] Add the local-only section after owner login; GET config without starting anything and display off/on/unavailable states.
- [x] Let the owner provide the physical address, DNS name, port, peer subnets, PEM filenames and encrypted-key passphrase; submit the current config revision with a freshly issued CSRF token, clear the passphrase and display failures without secret values.
- [x] Provide explicit firewall assessment and start/stop actions, including a way to stop during startup. Render only on the loopback origin; rely on the server for all authority and network validation.
- [x] Validate the final frontend build and visually exercise login, configuration failure, firewall/start/stop states with synthetic data and mocked network-side prerequisites. The browser test used a fake listener and did not open a private socket; real listener and separate-device acceptance remain open. The actual firewall was not modified and collection stayed off.
