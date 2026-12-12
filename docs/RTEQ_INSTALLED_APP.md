# RteQ on a phone

## Installing after release

Open RteQ over HTTPS in the phone browser. Sign in, open the account menu and choose **Install RteQ** when the browser offers installation. On iPhone or iPad use Safari's **Share → Add to Home Screen** and keep **Open as Web App** enabled if offered. Launch from the RteQ icon. If an older shortcut still opens the site, add a new one from the updated app entry at `/app`.

This is the installed web app (PWA). The separate Expo Android project has its own release process and sign-in policy. This change does not install a native package, distribute an update or modify that project.

## What to expect

- The RteQ mark animates while the app checks your session. The usual minimum is 2.2 seconds. Reduced motion skips the animation and delay. Resuming an already open window or navigating within the app does not replay the intro.
- A signed-out or expired session requires sign-in. Existing MFA and browser-session verification continue to apply. An installed window can require a separate sign-in from its browser.
- Staff, including custom staff roles, open their workspace. Customers and dealers open their portal. Personal accounts open their orders, and businesses awaiting approval see their approval status. Existing server permissions remain in effect.
- Press the logo at the top of the menu to return to the current workspace or portal and close the drawer. The browser has a separate website preview action. The installed app hides that action and offers explicit browser links for public pages such as product details.
- A connection is required. After successful worker activation an unavailable backend page can show a generic retry screen. The worker does not save account pages or API responses in Cache Storage.

## Release checks

Check the final HTTPS origin serves the manifest, worker and icons with their correct content types. Confirm a direct visit to `/app` bypasses website routing and public SEO. Confirm normal browser visits to `/` and `/el` still show the public website.

Install on an Android phone and on an iPhone. Check the home-screen icon, standalone display, account landing page, safe areas, a slow network, reduced motion, offline retry, session expiry, MFA, sign-out, password recovery, account invitations, deep links, and logo navigation. Verify mobile menu access in portrait and landscape. Repeat with restricted accounts and a staff member switching to the portal. Browser automation covers synthetic sessions and offline behavior but cannot certify installation on physical devices.
