// Super+O: cycle overlapping windows using CoreGraphics, including
// dialogs AeroSpace excludes. Covered windows count as on-screen; minimized
// windows and windows parked off-screen on other workspaces do not.
// Run with --list to inspect candidates, or --raise <CGWindowID> to recover
// one directly. No window titles are read through Screen Recording APIs.
ObjC.import('Cocoa');
ObjC.import('CoreGraphics');

function overlaps(first, second) {
    return first.X < second.X + second.Width && second.X < first.X + first.Width &&
        first.Y < second.Y + second.Height && second.Y < first.Y + first.Height;
}

function focusedWindow(candidates) {
    const active = $.NSWorkspace.sharedWorkspace.frontmostApplication;
    return active && candidates.find(candidate => candidate.processId === active.processIdentifier);
}

function aerospace(command) {
    const shell = Application.currentApplication();
    shell.includeStandardAdditions = true;
    return shell.doShellScript('PATH=/opt/homebrew/bin:/usr/local/bin:$PATH aerospace ' + command);
}

function selectableWindows(candidates, managed) {
    // macOS activation reaches the front window of each process. Keep
    // additional windows only if AeroSpace can focus them by ID.
    const processes = new Set();
    return candidates.filter(candidate => {
        if (!processes.has(candidate.processId)) {
            processes.add(candidate.processId);
            return true;
        }
        return managed.has(candidate.id);
    });
}

function nextWindow(candidates, focused) {
    // The focused display can change before macOS activates an app there.
    // AeroSpace's AppKit index is one-based, unlike the NSScreen array.
    const display = Number(aerospace(
        "list-monitors --focused --format '%{monitor-appkit-nsscreen-screens-id}'"));
    const local = candidates.filter(candidate => candidate.display === display);
    if (!focused || focused.display !== display) return local[0];
    // CoreGraphics lists windows front to back. Raising the last match
    // rotates the stack. Raising the second would toggle just the top two.
    for (let index = local.length - 1; index >= 0; index--) {
        const candidate = local[index];
        if (candidate.id !== focused.id && overlaps(candidate.bounds, focused.bounds)) {
            return candidate;
        }
    }
}

function screenWindows() {
    const screens = $.NSScreen.screens;
    const desktopTop = screens.objectAtIndex(0).frame.size.height;
    const displays = [];
    for (let index = 0; index < screens.count; index++) {
        const frame = screens.objectAtIndex(index).frame;
        displays.push({x: frame.origin.x,
            y: desktopTop - frame.origin.y - frame.size.height,
            width: frame.size.width, height: frame.size.height});
    }

    const windows = ObjC.deepUnwrap(ObjC.castRefToObject(
        $.CGWindowListCopyWindowInfo(17, 0))); // on-screen, excluding desktop
    const candidates = [];
    for (const info of windows) {
        if (info.kCGWindowLayer !== 0) continue;
        if (info.kCGWindowOwnerName === 'osascript') continue;
        const bounds = info.kCGWindowBounds;
        const centerX = bounds.X + bounds.Width / 2;
        const centerY = bounds.Y + bounds.Height / 2;
        const displayIndex = displays.findIndex(display =>
            centerX >= display.x && centerX < display.x + display.width &&
            centerY >= display.y && centerY < display.y + display.height);
        if (displayIndex < 0) continue;
        const processId = info.kCGWindowOwnerPID;
        const app = $.NSRunningApplication.runningApplicationWithProcessIdentifier(processId);
        // Nextcloud shows its update dialog as a menu bar app. Keep other
        // accessory apps out of the cycle, including layer-zero borders.
        const policy = Number(app.activationPolicy);
        const nextcloud = policy === 1 &&
            ObjC.unwrap(app.bundleIdentifier) === 'com.nextcloud.desktopclient';
        if (policy !== 0 && !nextcloud) continue;
        candidates.push({id: info.kCGWindowNumber, processId, app, bounds,
            display: displayIndex + 1});
    }

    return candidates;
}

function raiseWindow(target, managed, original) {
    // An unmanaged app (e.g. App Store) can cover a window AeroSpace
    // still considers focused. Activate the exact process through macOS.
    // This also works without System Events assistive access.
    if (!target.app.activateWithOptions(2)) return;
    if (managed.has(target.id)) {
        // App activation alone can leave AeroSpace focused on the old window.
        aerospace('focus --window-id ' + target.id);
    }

    // Let activation finish before moving the pointer. Otherwise focus-
    // follows-mouse can select the window that still covers the target.
    delay(0.15);
    const updated = screenWindows();
    const current = focusedWindow(updated);
    if (!current) return;
    if (current.id !== target.id) {
        // Retry once if the original window regained focus. Leave a newer
        // selection alone and recheck that the target is still on screen.
        if (!original || current.id !== original.id) return;
        const retry = updated.find(candidate => candidate.id === target.id);
        if (retry) raiseWindow(retry, managed);
        return;
    }

    const bounds = current.bounds;
    $.CGWarpMouseCursorPosition($.CGPointMake(
        bounds.X + bounds.Width / 2, bounds.Y + bounds.Height / 2));
}

function run(args) {
    const identifiers = aerospace("list-windows --workspace visible --format '%{window-id}'");
    const managed = new Set(identifiers.split(/\s+/).map(Number));
    const candidates = selectableWindows(screenWindows(), managed);
    if (args[0] === '--list') {
        return candidates.map(candidate => ObjC.unwrap(candidate.app.localizedName) +
            ' [' + candidate.id + ']'
        ).join('\n');
    }
    const original = focusedWindow(candidates);
    const target = args[0] === '--raise'
        ? candidates.find(candidate => String(candidate.id) === args[1])
        : nextWindow(candidates, original);
    if (!target && args[0] === '--raise') {
        throw new Error('Window is no longer available on the current screens.');
    }
    if (!target) return;

    raiseWindow(target, managed, original);
}
