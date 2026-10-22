# RTEQ POS Windows shell

This Electron application opens the central RTEQ OS POS route in a dedicated Windows x64 window. Catalog, users, sale drafts and shift records remain server-side. USB keyboard-wedge scanners can type into the search control. Terminal setup lists installed Windows printers and can send an explicit setup-only test slip to a selected printer through the Windows print dialog. The slip is not a tax receipt. Sale receipts and sale finalization are not implemented, and exact printer, scanner, cash-drawer and card-terminal support is not certified without device testing.

## Local setup

1. Install Node.js 22.12 or newer and run `npm install` in this directory.
2. Create `%APPDATA%\rteq-pos-desktop\pos-config.json` from `pos-config.example.json`.
3. Set `serverUrl` to the approved HTTPS RTEQ OS origin. The shell rejects non-HTTPS and off-domain production origins.
4. Run `npm start`.

The app does not queue or finalize sales offline. Existing centrally saved drafts can be resumed after the connection returns.

## Windows distribution

Set `WINDOWS_CERT_SUBJECT` to the verified RTEQ code-signing certificate subject and `RTEQ_POS_UPDATE_URL` to an HTTPS static update feed before running `npm run dist:win`. Packaging fails when a signing certificate is unavailable. The NSIS installer creates Start Menu and desktop shortcuts; updates are checked only when a signed package is installed and a verified HTTPS update feed is configured.

The code-signing certificate, publisher identity, production server hostname, update feed, release workflow and actual Windows device models have not been supplied or tested. Do not distribute an installer until those are configured and verified.
