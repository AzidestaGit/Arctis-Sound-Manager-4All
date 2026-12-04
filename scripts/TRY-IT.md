# Try the fork (without installing it)

## What this does
It opens your changed version of the app in its own bubble.
Your normal app, and the settings it saved, are not touched.

The bubble has three parts:
- **Its own settings folder:** `~/.cache/asm-fork-try/home`. Your real folder, `~/.config/arctis_manager`, is never used.
- **Its own Python tools:** `~/.cache/asm-fork-try/venv`. Nothing is installed on your computer.
- **Its own message line** (D-Bus). The trial app cannot talk to your normal app.

## Start it
1. Open a terminal and go to the try-it folder:
   `cd /home/azidesta/.kiro/crew/workspace-member-soundy/asm-try`
   (This folder holds the combined branch, `integration/all`.)
2. Run: `scripts/try-fork.sh`
   - It builds the Python tools the first time. This takes a few minutes and downloads about 500 MB.
   - Then the window opens. It shows "No device detected". That is normal here.

This starts the window only. It cannot change your sound.
Buttons that start or stop background services do nothing in this mode.

## Turn on Master mix
1. Click **Settings** on the left.
2. Find the box **Where sound goes**.
3. Flip **Mix everything into one Master output** to **On**.
4. Flip **System sounds channel** to **On** if you want that too.
5. Click **Channels**. New cards appear: **Master mix** and **System sounds**.

Without the background part, the cards show up but no sound moves. That is on purpose.

## Try it with real sound (optional)
Run: `scripts/try-fork.sh --with-daemon`

This starts the fork's background part too. It does talk to your headset and your sound system.
Before you do it, stop your normal app's background part:
`systemctl --user stop arctis-manager`
(This command stops the normal app's background part until you start it again.)

## Start with a copy of your settings (optional)
Run: `scripts/try-fork.sh --copy-settings`
This copies your settings into the bubble. The originals stay as they are.

## Undo
- Turn the switch **Off** in Settings.
- To wipe everything the trial made: `scripts/try-fork.sh --reset`
  (This deletes only the `home`, `venv` and `shim` folders inside `~/.cache/asm-fork-try`.)

## Stop and go back to the normal app
1. Close the trial window, or press `Ctrl+C` in the terminal.
2. If you used `--with-daemon`, start the normal background part again:
   `systemctl --user start arctis-manager`
3. Open your normal app as usual.

## If something looks wrong
Close the trial window. Your normal app and settings were never changed.
Not tested on a real headset yet.
