# Roblox Account Manager

Keeps your own Roblox accounts in one window on your PC. Needs Windows and Python 3, nothing else.

Start it by double-clicking **Start Account Manager.bat**.

The first time, you create a password. You enter it every time you open the app.

## What it does

- **Add account**: choose **Log in with Roblox** to use your username and password on Roblox's own login page (needs Edge or Chrome), or paste a `.ROBLOSECURITY` cookie. The cookie is checked with Roblox before it is saved. Adding the same account again updates its cookie.
- **Copy cookie**: copies the selected account's cookie after you enter your password. The cookie stays out of Windows clipboard history and is cleared after 30 seconds.
- **Check cookie**: asks Roblox whether the cookie still works.
- **Launch game**: opens the Roblox player logged in as the selected account.
- **Open Roblox home**: opens the Roblox player at its home screen as the selected account.
- **Settings** has categories on the left: Playing, Roblox updates, Appearance, Security and Backup:
  - **Multi Roblox** keeps several Roblox windows open. Turn it on with Roblox closed, and leave this app open while you play. Roblox does not officially support it, and an update could break it. **Close all Roblox** also closes the hidden Roblox that stays in the background after you close its window. If Roblox needs an update, the app installs it before launching, because Roblox's own updater closes your other windows.
  - **Custom launcher** opens Roblox through another `.exe`, such as Bloxstrap. It receives a login link for your account, so only use one you trust.
  - **Roblox updates** checks when you open the app and installs the official update. It only runs an installer signed by Roblox Corporation, and never while Roblox is open.
  - **Change password** needs the current password.
- **Select several accounts**: hold Ctrl and click, hold Shift and click for a range, or press Ctrl+A. You can then launch, check or remove them together. Launching several needs Multi Roblox, and they open about 8 seconds apart. Copying a cookie and editing a note work on one account at a time.
- **Edit note**, **Remove** and **Search** keep the list tidy.

## Getting your cookie

You only need this if you do not use **Log in with Roblox**.

1. Log in at roblox.com in your browser.
2. Press F12, open **Application** (**Storage** in Firefox), then **Cookies**, then `https://www.roblox.com`.
3. Copy the whole value of `.ROBLOSECURITY`.

Logging out in the browser cancels that cookie. To add a second account, use a private window and close it without logging out.

## Keeping it safe

- A cookie works like a password that skips 2-step verification. Never send one to anybody.
- Cookies are saved encrypted in `.roblox-account-manager` in your user folder. Opening that file takes both your password and your Windows login on this PC, so it cannot be moved to another PC.
- While the app is open and unlocked, anyone at your PC can launch games as your accounts. Close it when you walk away.
- If you forget the password, close the app, delete `accounts.dat` from that folder and add your accounts again.
- The encryption does not protect you from malware that is running while you type your password or have the app open.
- This app never sees or saves your Roblox password. The login window uses temporary browser data, which is deleted when it closes.
- Cookies are only ever sent to roblox.com. A custom launcher gets a one-time login link, not the cookie.
- If a cookie leaks, use "Log out of all other sessions" in Roblox's security settings and change your password.

## Files

- `account_manager.pyw`: the window
- `core.py`: storage, clipboard and Roblox requests
- `player.py`: opening, updating and multi Roblox
- `login.py`: the Roblox login window

## Check all, favorites, joining players and backups

- **Check all** (top of the window) tests every saved cookie and lists any that have expired.
- **Favorites**: paste a game or server link, choose **★ Save** and give it a name. Pick it later from the arrow next to the game box. **Unsave** removes the one in the box.
- **Join a player**: type `@username` or paste their profile link (`roblox.com/users/…/profile`) and choose **Launch game**. It only works if they are in a game and their privacy settings let your account join them.
- **Private servers**: the game box accepts `roblox.com/games/…?privateServerLinkCode=…` and `roblox.com/share?code=…&type=Server`.
- **Settings → Backup**: *Back up…* saves an encrypted copy of your accounts and favorites. It opens on any PC with your app password, so anyone who gets the file can try to guess that password: use a long one and keep the file safe. *Restore…* adds the accounts from a backup to your list. Older backups from this PC still restore.

## Account details, auto-lock and updates

- **Robux** fills in when you use **Check cookie** or **Check all**. **Last played** shows when this app last launched each account.
- **Auto-lock** (Settings) hides the app after it is left alone for the time you pick (10 minutes at first) and asks for your password. Games keep running. Cancel closes the app. Press **Ctrl+L** to lock straight away.
- **Update notice**: when a newer version is published, a blue **Get v…** button appears at the top. It opens the download page; nothing is downloaded or installed by itself. Unzip the new version over the old folder; your accounts are kept.

## Themes, groups, reordering and auto-rejoin

- **Theme** (Settings → Appearance): Dark, Light, or Match Windows. The password screen always follows Windows, because your choice is saved inside the locked file.
- **Groups**: select accounts, choose **Set group**, and type a name such as `Alts`. Pick a group from the list at the top to show only it, with all of its accounts selected and ready to launch.
- **Drag to reorder**: drag an account up or down the list. Clear the search and show All accounts first.
- **Auto-rejoin**: tick it before **Launch game**. If one of those Roblox windows closes or crashes, the app launches that account into the same game again, about 10 seconds later. It stops for an account after 5 rejoins in an hour. Untick it, or use **Close all Roblox**, before closing Roblox on purpose. It does not notice when Roblox shows a "Disconnected" message but stays open.

## Importing a list and auto-refresh

- **Import list** (top of the window) opens a box where you paste accounts, one per line, as `username:password:cookie`. You can leave out either the cookie or the password. A line with only `username:password` works only when Roblox does not ask for a captcha.
- **Saving the password** (from the list) lets the app refresh the cookie by itself. When a saved cookie stops working during a launch or check, the app signs in again with the password to get a new one.
- **If Roblox asks for a captcha or a 2-step code**, it cannot be refreshed silently. The account is marked Expired, and you add it again with **Log in with Roblox**.
- Passwords are stored encrypted in the same file as the cookies, which opens only with your app password on this PC (backups open on any PC with the password).
- **A password only helps while it is correct.** If you buy an account and the seller still knows the password, they can keep invalidating your cookie. Logging in once and turning on 2-step verification is the only way to fully control it.

## More cookie tools (1.8.0)

The **Cookies** button at the top holds:
- **Check all now** — tests every cookie and marks the dead ones.
- **Refresh expired cookies** — signs in again, from the saved password, for every Expired account that has one.
- **Open Roblox security settings** — opens the page where you turn on 2-step verification and log out other sessions. This is the only real fix when someone else keeps the password.

In **Settings → Cookies**:
- **Keep cookies signed in** uses each cookie every 25 minutes while the app is open, so they do not go stale from disuse.
- **Check on open** checks every cookie in the background when the app starts.

Other changes:
- The **Cookie** column now shows when each cookie was last checked (for example "Active · 5m ago").
- Failures say more: "logged out", "blocked (403)", "no internet", and so on.
- **Import** has a **2-step code** box. If an account uses 2-step verification, type its current 6-digit code and import again. This step is experimental; if it does not go through, use **Log in with Roblox** for that account. A captcha still cannot be answered without the login window.
