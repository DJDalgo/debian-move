"""Explain a GNOME power request denied by AppBridge's own APT transaction.

This runs as the signed-in user. logind still owns all shutdown decisions.
"""
import os
from pathlib import Path
import time

STATE = Path("/var/lib/debian-move")
SESSION = "org.gnome.SessionManager"
PATH = "/org/gnome/SessionManager"
ACTIONS = {"ConfirmedReboot": ("Reboot", "Restart"),
           "ConfirmedShutdown": ("Shutdown", "Power Off")}


def appbridge_block(rows):
    for what, name, _reason, mode, uid, pid in rows:
        if ("shutdown" not in what.split(":") or name != "APT" or uid != 0
                or mode not in ("block", "block-weak") or type(pid) is not int or pid < 1):
            continue
        try:
            group = Path(f"/proc/{pid}/cgroup").read_text(encoding="ascii").splitlines()
        except (OSError, UnicodeError):
            continue
        if "0::/system.slice/debian-move-appbridge.service" in group:
            return True
    return False


class Attempt:
    """Only pair a confirmed power request with an immediately cancelled end session."""
    pending = None

    def confirmed(self, member, rows):
        self.pending = ((member, time.monotonic()) if member in ACTIONS and appbridge_block(rows)
                        else None)

    def resumed(self):
        value, self.pending = self.pending, None
        if value and 0 <= time.monotonic() - value[1] < 12:
            return ACTIONS[value[0]]
        return None


def run():
    uid = os.getuid()
    if (uid < 1000 or not os.access(STATE / "appbridge.json", os.R_OK)
            or (STATE / "apps-complete").exists()):
        return
    from gi.repository import Gio, GLib

    system = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    session = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    loop = GLib.MainLoop()
    attempt = Attempt()
    marker = Path(f"/run/user/{uid}/debian-move-power-wait")
    active = None
    retry_until = 0

    def blockers():
        try:
            rows, = system.call_sync("org.freedesktop.login1", "/org/freedesktop/login1",
                                     "org.freedesktop.login1.Manager", "ListInhibitors", None,
                                     GLib.VariantType.new("(a(ssssuu))"), Gio.DBusCallFlags.NONE,
                                     1200, None).unpack()
            return rows
        except GLib.Error:
            return None

    def renew():
        try:
            fd = os.open(marker, os.O_CREAT | os.O_WRONLY | os.O_NONBLOCK | os.O_NOFOLLOW
                         | os.O_CLOEXEC, 0o600)
            try:
                os.utime(fd)
            finally:
                os.close(fd)
        except OSError:
            pass  # The worker always retains its normal package protections.

    def keep_paused():
        # Keep new installs out of the way while GNOME's normal confirmation
        # dialog is open. An abandoned marker expires even after a crash.
        if retry_until <= time.monotonic():
            return False
        renew()
        return True

    def explain(method, label):
        nonlocal active
        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        Gtk.init()
        if active:
            active.destroy()
        active = window = Gtk.Window(title="AppBridge")
        window.set_icon_name("debian-move")
        window.set_resizable(False)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        for side in ("top", "bottom", "start", "end"):
            getattr(content, "set_margin_" + side)(24)
        window.set_child(content)
        title = Gtk.Label(xalign=0)
        title.add_css_class("title-2")
        detail = Gtk.Label(xalign=0, wrap=True, max_width_chars=48)
        detail.set_size_request(385, -1)
        buttons = Gtk.Box(spacing=10, halign=Gtk.Align.END)
        cancel = Gtk.Button(label="Stay on")
        retry = Gtk.Button(label=label + "…")
        retry.add_css_class("suggested-action")
        buttons.append(cancel)
        buttons.append(retry)
        for widget in (title, detail, buttons):
            content.append(widget)
        started = time.monotonic()

        def close(*_):
            nonlocal active
            if active is window:
                active = None
                if attempt.pending is None and not retry_until:
                    try:
                        marker.unlink(missing_ok=True)
                    except OSError:
                        pass
            return False

        def update():
            if active is not window:
                return False
            if time.monotonic() - started > 300:
                window.close()
                return False
            renew()
            rows = blockers()
            if rows is None or appbridge_block(rows):
                title.set_text("Finishing an app installation")
                detail.set_text("Debian paused your power request to protect an update. "
                                "Keep your PC plugged in. You can try again here when the update finishes.")
                retry.set_sensitive(False)
            else:
                title.set_text("The package update has finished")
                detail.set_text("Save your work. Choose " + label + " to reopen the normal GNOME confirmation. "
                                "AppBridge will check remaining apps when you sign back in.")
                retry.set_sensitive(True)
            return True

        def again(_button):
            nonlocal retry_until
            # Never initiate a power action on a signal or a timer. Only this
            # fresh user click may reopen GNOME's normal confirmation dialog.
            if not update() or not retry.get_sensitive():
                return
            try:
                session.call_sync(SESSION, PATH, SESSION, method, None, None,
                                  Gio.DBusCallFlags.NONE, 3000, None)
            except GLib.Error:
                title.set_text("Use the desktop power menu")
                detail.set_text("Close this message and try the power button in the top right of your desktop.")
                retry.set_sensitive(False)
            else:
                retry_until = time.monotonic() + 85
                GLib.timeout_add_seconds(1, keep_paused)
                window.close()

        window.connect("close-request", close)
        cancel.connect("clicked", lambda *_: window.close())
        retry.connect("clicked", again)
        update()
        GLib.timeout_add_seconds(1, update)
        window.present()

    def confirm(_bus, _name, _path, _interface, member, _args, *_):
        nonlocal retry_until
        if member in ("Canceled", "Closed"):
            retry_until = 0
        if member in ACTIONS:
            attempt.confirmed(member, blockers() or [])
            if attempt.pending:
                renew()

    def running(*_):
        action = attempt.resumed()
        if action:
            explain(*action)

    def check_done():
        if not active and (STATE / "apps-complete").exists():
            loop.quit()
            return False
        return True

    session.signal_subscribe("org.gnome.Shell", SESSION + ".EndSessionDialog", None,
                             PATH + "/EndSessionDialog", None, Gio.DBusSignalFlags.NONE, confirm)
    session.signal_subscribe(SESSION, SESSION, "SessionRunning", PATH, None,
                             Gio.DBusSignalFlags.NONE, running)
    GLib.timeout_add_seconds(15, check_done)
    loop.run()


if __name__ == "__main__":
    run()
