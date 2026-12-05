#!/usr/bin/env bash
# Try this fork's app without installing it and without touching your
# installed Arctis Sound Manager or its saved settings.
#
#   scripts/try-fork.sh                 window only (safe: no sound changes)
#   scripts/try-fork.sh --with-daemon   window + this fork's background part
#   scripts/try-fork.sh --copy-settings start with a COPY of your current settings
#   scripts/try-fork.sh --reset         delete the trial's own settings and venv
#
# How it stays separate:
#   * HOME is pointed at a trial folder, so every settings file the app writes
#     lands there, not in ~/.config/arctis_manager.
#   * It runs on its own private message bus (dbus-run-session), so it cannot
#     talk to your installed app's background part, or take its place.
#   * Its Python packages live in a separate venv outside the repo.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TRY_ROOT="${ASM_TRY_ROOT:-${XDG_CACHE_HOME:-$HOME/.cache}/asm-fork-try}"
TRY_HOME="$TRY_ROOT/home"
VENV="$TRY_ROOT/venv"
REAL_HOME="$HOME"

with_daemon=0
copy_settings=0
for arg in "$@"; do
  case "$arg" in
    --with-daemon) with_daemon=1 ;;
    --copy-settings) copy_settings=1 ;;
    --reset)
      rm -rf "$TRY_HOME" "$VENV" "$TRY_ROOT/shim"
      echo "Trial settings and venv removed ($TRY_HOME and $VENV). Your real settings were not touched."
      exit 0 ;;
    -h|--help) sed -n '2,17p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "Unknown option: $arg (try --help)"; exit 2 ;;
  esac
done

command -v dbus-run-session >/dev/null || { echo "Needs dbus-run-session (package 'dbus')."; exit 1; }
command -v uv >/dev/null || command -v python3 >/dev/null || { echo "Needs uv or python3."; exit 1; }

# 1. Separate Python environment, outside the repo (first run downloads Qt, a few minutes).
if [ ! -x "$VENV/bin/python" ]; then
  echo "First run: building a separate Python environment in $VENV ..."
  mkdir -p "$TRY_ROOT"
  if command -v uv >/dev/null; then uv venv "$VENV"; else python3 -m venv "$VENV"; fi
  DEPS=(babel dbus-next pillow pulsectl pyside6 pyudev pyusb ruamel-yaml)
  if command -v uv >/dev/null; then uv pip install --python "$VENV/bin/python" "${DEPS[@]}"
  else "$VENV/bin/pip" install "${DEPS[@]}"; fi
fi

# 2. Trial home. Optional copy of the real settings (copied, never written back).
mkdir -p "$TRY_HOME/.config"
if [ "$copy_settings" = 1 ] && [ -d "$REAL_HOME/.config/arctis_manager" ]; then
  rm -rf "$TRY_HOME/.config/arctis_manager"
  cp -a "$REAL_HOME/.config/arctis_manager" "$TRY_HOME/.config/arctis_manager"
  echo "Copied your settings into the trial folder. The originals are untouched."
fi

echo "Trial settings folder: $TRY_HOME/.config/arctis_manager"
echo "Your real settings (not used, not changed): $REAL_HOME/.config/arctis_manager"
if [ "$with_daemon" = 1 ]; then
  cat <<'WARN'

WARNING: --with-daemon starts this fork's background part. It really talks to
your headset and to PipeWire (it creates and routes sound devices). It is
separate from your installed app's settings, but if your installed app is also
running, stop it first (systemctl --user stop arctis-manager) or the two will
fight over the same audio devices. Closing this script stops the trial daemon;
log out/in or restart your installed app to get the normal sound routing back.
WARN
fi

# 3. Run. XAUTHORITY keeps the screen permission that HOME would otherwise hide.
export XAUTHORITY="${XAUTHORITY:-$REAL_HOME/.Xauthority}"
export HOME="$TRY_HOME"
export XDG_CONFIG_HOME="$TRY_HOME/.config"
export XDG_CACHE_HOME="$TRY_HOME/.cache"
export XDG_DATA_HOME="$TRY_HOME/.local/share"
export XDG_STATE_HOME="$TRY_HOME/.local/state"
export PYTHONPATH="$REPO/src"
[ "${ASM_TRY_OFFSCREEN:-0}" = 1 ] && export QT_QPA_PLATFORM=offscreen  # for testing without a screen
# Window-only mode: the app's start/stop/enable buttons would otherwise reach YOUR real
# systemd user services (they use the login session, not HOME). Put a do-nothing
# "systemctl" first on PATH.
if [ "$with_daemon" = 0 ]; then
  mkdir -p "$TRY_ROOT/shim"
  # Questions (is-active, status, show, ...) go to the real systemctl, so the
  # window sees your real services. Anything that changes a service is ignored.
  REAL_SYSTEMCTL="$(command -v systemctl || echo /usr/bin/systemctl)"
  cat > "$TRY_ROOT/shim/systemctl" <<EOF
#!/bin/sh
for a in "\$@"; do
  case "\$a" in
    start|stop|restart|reload|try-restart|reload-or-restart|try-reload-or-restart|enable|disable|mask|unmask|kill|reset-failed|daemon-reload|daemon-reexec|link|edit|revert|preset|isolate|set-environment|unset-environment|import-environment|add-wants|add-requires)
      echo "trial: systemctl \$a ignored" >&2; exit 3 ;;
  esac
done
exec "$REAL_SYSTEMCTL" "\$@"
EOF
  chmod +x "$TRY_ROOT/shim/systemctl"
  export PATH="$TRY_ROOT/shim:$PATH"
fi
export WITH_DAEMON="$with_daemon" PY="$VENV/bin/python"

exec dbus-run-session -- bash -c '
  if [ "$WITH_DAEMON" = 1 ]; then
    "$PY" -c "from arctis_sound_manager.scripts.daemon import main; main()" &
    DAEMON=$!
    trap "kill $DAEMON 2>/dev/null" EXIT
    sleep 3
  fi
  "$PY" -c "from arctis_sound_manager.scripts.gui import main; main()"
'
