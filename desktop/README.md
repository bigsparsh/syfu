# SYFU Desktop

Extract the entire archive to a short path. Open Install.cmd on Windows or
Install.command on macOS/Linux to copy into your user applications folder.
Alternatively run SYFU.cmd or SYFU.command directly. The package includes
Python and the built web client. Edge or Chrome opens an app window.
Other browsers open a tab. Use Settings > Quit SYFU to release port 48761.
Closing the window leaves the service running for up to five idle minutes.

The app uses local time and stores data separately from the installed files.
Settings shows the exact workspace. A new install starts empty. Development
databases, browser profiles and credentials are never shipped. The workspace
is shared by desktop installations under the same OS account.

## Gemini
Choose local mode or configure Gemini in Settings. A blank model uses the
configured fallback list. The desktop stores the API key in Windows Credential
Manager, macOS Keychain or Linux Secret Service. Linux requires an unlocked
Secret Service session. No plaintext fallback is created. Environment keys
still work after deleting a saved key. Chat sends relevant data to Gemini.
Deep web research may require additional Playwright Chromium installation.

## Recovery
Download a backup from Settings while no other operations are running.
Store the ZIP privately. It is unencrypted and includes tasks, activity logs,
Markdown files, research, conversations, browser preferences and chat history.
OS credentials, environment files and the browser profile are excluded.
Use only trusted backups. Quit SYFU. Run Restore.cmd or Restore.command and
paste the ZIP path. A successful restore keeps the previous workspace in a
dated sibling folder. Launch again to apply browser preferences. Backups
support up to 2 GiB uncompressed. Before the first database upgrade a snapshot
of the existing main.db is kept under migration-backups.

For upgrades, back up first, quit, and move the installed application folder
aside before running Install again. For removal, quit and remove the app folder
and launcher shortcut. Remove the Gemini key in Settings before uninstalling.
Removing application files leaves your data and backups intact.

This local development build is unsigned. No cloud sync or automatic updates.
