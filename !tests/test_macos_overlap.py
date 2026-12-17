"""Opt-in live test. Start with overlapping windows on one display.

Set MACOS_OVERLAP_WINDOWS to their IDs in cycle order, focused window first.
The test changes focus and moves the pointer. It sends no keys.
"""
import os
from pathlib import Path
import shutil
import subprocess
import time
import unittest


DIRECTORY = Path(__file__).resolve().parents[1] / 'aerospace/.config/aerospace'
SCRIPT = DIRECTORY / 'recover-window.js'


@unittest.skipUnless(shutil.which('node'), 'requires Node to simulate macOS windows')
class OverlapTests(unittest.TestCase):
    def test_cycle_without_picker(self):
        # Run the actual shortcut against a front-to-back window list. The
        # second and third windows belong to the same app and share a frame.
        simulation = r"""
        const assert = require('node:assert/strict');
        const ObjC = {
            import() {}, unwrap: value => value, deepUnwrap: value => value,
            castRefToObject: value => value
        };
        let order = [1, 2, 3, 4];
        let active = 1;
        let managedFocus;
        const owner = identifier => ({3: 2, 6: 1})[identifier] || identifier;
        const left = identifier => ({4: 500, 7: -1000})[identifier] || 0;
        let focusedDisplay = 1;
        let pointer;
        let nextFocus;
        let raising = false;
        function raise(identifier) {
            order = [identifier, ...order.filter(other => other !== identifier)];
        }
        function delay() {
            raising = false;
            if (nextFocus) {
                active = owner(nextFocus);
                raise(nextFocus);
                nextFocus = undefined;
            }
        }
        const $ = {
            NSRunningApplication: {
                runningApplicationWithProcessIdentifier(processId) {
                    return {
                        activationPolicy: [5, 8].includes(processId) ? '1' : '0',
                        bundleIdentifier: processId === 8 ? 'com.nextcloud.desktopclient' : null,
                        activateWithOptions() {
                            active = processId;
                            raising = true;
                            raise(order.find(identifier => owner(identifier) === processId));
                            return true;
                        }
                    };
                }
            },
            NSScreen: {screens: {count: 2, objectAtIndex: index => ({
                frame: {origin: {x: -1000 * index, y: 0}, size: {width: 1000, height: 600}}
            })}},
            NSWorkspace: {sharedWorkspace: {get frontmostApplication() {
                return {processIdentifier: active};
            }}},
            CGWindowListCopyWindowInfo: () => order.map(identifier => ({
                kCGWindowOwnerPID: owner(identifier), kCGWindowNumber: identifier,
                kCGWindowLayer: 0, kCGWindowBounds: {
                    X: left(identifier), Y: 0, Width: 500, Height: 500
                }
            })),
            CGPointMake: (x, y) => [x, y],
            CGWarpMouseCursorPosition(position) {
                assert.equal(raising, false, 'wait for activation before moving the pointer');
                pointer = position;
            }
        };
        // AeroSpace's child process cannot read System Events windows.
        const Application = () => { throw Error('assistive access denied'); };
        Application.currentApplication = () => ({
            doShellScript(command) {
                if (command.includes('list-monitors --focused')) return String(focusedDisplay);
                if (command.includes('list-windows')) return '2\n3\n7';
                const identifier = Number(command.match(/--window-id (\d+)$/)[1]);
                if (identifier === 1) throw Error('unmanaged App Store window');
                if (active !== owner(identifier)) return; // AeroSpace still has Ghostty focused.
                managedFocus = identifier;
                active = owner(identifier);
                raising = true;
                raise(identifier);
            }
        });
        order.push(5); // A border overlay must never receive focus.
        order.push(6); // Unmanaged secondary window of the first app.
        for (const expected of [3, 2, 1]) {
            if (expected === 3) nextFocus = 1;
            run([]);
            assert.equal(order[0], expected);
            assert.equal(active, owner(expected));
            assert.deepEqual(pointer, [250, 250]);
        }
        // A user switch to an unrelated window cancels the pending move.
        nextFocus = 4;
        pointer = null;
        run([]);
        assert.equal(active, 4);
        assert.equal(pointer, null);
        order = [4, 1];
        run([]);
        assert.equal(pointer, null);

        // After changing displays macOS can focus SystemUIServer or keep
        // the previous app active. Only the destination display is eligible.
        order = [1, 2, 7];
        active = 99;
        focusedDisplay = 2;
        run([]);
        assert.equal(active, 7);
        assert.equal(managedFocus, 7);
        assert.deepEqual(pointer, [-750, 250]);
        focusedDisplay = 1;
        run([]);
        assert.equal(active, 1);
        run([]);
        assert.equal(active, 2);
        order = [2, 1];
        focusedDisplay = 2;
        pointer = null;
        run([]);
        assert.equal(active, 2);
        assert.equal(pointer, null);

        // The Nextcloud updater and the border overlay both belong to
        // accessory apps. Only the updater should enter the cycle.
        focusedDisplay = 1;
        order = [2, 8, 5];
        run([]);
        assert.equal(active, 8);
        assert.deepEqual(pointer, [250, 250]);
        run([]);
        assert.equal(active, 2);
        """
        subprocess.run(['node'], input=simulation + '\n' + SCRIPT.read_text(),
                       text=True, check=True, timeout=5)


def front_window(identifiers):
    return subprocess.check_output([
        'osascript', '-l', 'JavaScript', '-e', '''
        ObjC.import('Cocoa');
        const owner = $.NSWorkspace.sharedWorkspace.frontmostApplication.processIdentifier;
        const windows = ObjC.deepUnwrap(ObjC.castRefToObject(
            $.CGWindowListCopyWindowInfo(17, 0)));
        function run(identifiers) {
            const front = windows.find(window => identifiers.includes(String(window.kCGWindowNumber)));
            return front && front.kCGWindowOwnerPID === owner ?
                String(front.kCGWindowNumber) : 'no focus';
        }
        ''', *identifiers], text=True, timeout=5).strip()


@unittest.skipUnless(os.environ.get('MACOS_OVERLAP_WINDOWS'),
                     'requires overlapping macOS windows and the installed binding')
class LiveOverlapTests(unittest.TestCase):
    def test_selected_window_keeps_focus(self):
        identifiers = os.environ['MACOS_OVERLAP_WINDOWS'].split(',')
        self.assertEqual(front_window(identifiers), identifiers[0])
        for expected in identifiers[1:] + identifiers[:1]:
            # A direct osascript invocation has different macOS permissions.
            subprocess.run(['aerospace', 'trigger-binding', '--mode', 'main', 'ctrl-alt-o'],
                           check=True, timeout=5)
            time.sleep(1.2)
            self.assertEqual(front_window(identifiers), expected)
