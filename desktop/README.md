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

This local development build is unsigned. Workspace backups and application updates are manual.

## Google Workspace

Open Google in the desktop sidebar. Enable the APIs you want in a Google Cloud
project and configure the OAuth audience and test users. Use a Desktop app
OAuth client. Import its downloaded JSON in the setup wizard. Never commit this
file. Choose permissions per service, select Connect Google, then finish sign-in
in the browser. The callback uses a temporary 127.0.0.1 port. Reconnect to
expand access. Google may require verification or restrict access to test users.

Enable Gmail API, Calendar API, Tasks API and Photos Picker API as needed.
Docs, Sheets and Slides each need their own API plus Drive API for listings.
Refresh tokens and client configuration use the OS credential store. Google
data is cached in an unencrypted google.db file outside the backup archive.
Restoring a backup requires reconnecting accounts and reselecting photos.
Disconnect removes local Google cache and credentials for that account. Revoke
the Google grant separately at https://myaccount.google.com/connections.

Sync now refreshes the latest 20 inbox messages, 31 days of primary calendar
events, the first 100 default-list tasks, and up to 100 recent files per tab.
Optional scheduled reads run every 15 minutes while the server runs. Photos
are selected manually, up to 50 per import. Text previews cover plain text,
document paragraphs, the first sheet's A1:Z200 range and slide text boxes.
The file actions create text files or create and append to native Google files.
Google writes require review. A local task or calendar slot copied to Google
is a separate record. Later edits to the original do not silently propagate.

AI analysis sends selected content to Gemini. Chat search can send matching
cached snippets from every account that grants that permission. Explicitly
imported workspace records, chat logs and saved memories follow the normal
workspace backup and retention settings even after disconnect.
