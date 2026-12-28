# -*- coding: utf-8 -*-
"""The phone App's 「打開時要 Face ID」 switch: on unless the phone itself saved it off, and it only turns off after Face ID.

The rules are a pure Swift file (ios/ZookMobile/Core/LockPolicy.swift); ios/LockCheck/main.swift checks them. This test
compiles both for the Mac with swiftc and runs the check, and reads the App's code to see it goes through those rules."""
import os, re, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POLICY = ROOT / 'ios' / 'ZookMobile' / 'Core' / 'LockPolicy.swift'
CHECK = ROOT / 'ios' / 'LockCheck' / 'main.swift'
APP = ROOT / 'ios' / 'ZookMobile' / 'App.swift'
SWIFTC = '/usr/bin/swiftc'


class LockPolicyCheck(unittest.TestCase):
    def test_rules_compile_and_pass(self):
        self.assertTrue(POLICY.exists(), 'LockPolicy.swift is missing')
        self.assertTrue(CHECK.exists(), 'LockCheck/main.swift is missing')
        if not os.path.exists(SWIFTC) or not shutil.which('xcrun'): self.skipTest('no swiftc on this machine')
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, 'lockcheck')
            env = dict(os.environ, CLANG_MODULE_CACHE_PATH=os.path.join(tmp, 'mc'))
            made = subprocess.run([SWIFTC, '-swift-version', '5', str(POLICY), str(CHECK), '-o', out], capture_output=True, text=True, timeout=600, env=env)
            self.assertEqual(made.returncode, 0, made.stderr[-2000:])
            ran = subprocess.run([out], capture_output=True, text=True, timeout=60)
            self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
            self.assertIn('lock policy: ok', ran.stdout)


class AppUsesThePolicy(unittest.TestCase):
    def setUp(self):
        self.app = APP.read_text(encoding='utf-8')

    def test_launch_lock_follows_the_setting(self):
        self.assertNotRegex(self.app, r'@Published var locked = true', 'the launch lock must follow the setting')
        self.assertIn('LockPolicy.lockOnLaunch(', self.app)

    def test_a_setting_that_cannot_be_read_stays_locked(self):
        load = self.app[self.app.index('enum LockSetting'):]; load = load[load.index('static func load()'):]; load = load[:load.index('\n    }\n')]
        self.assertIn('== errSecSuccess else { return LockPolicy.required(stored: nil, preferenceOff: off) }', load)   # nil is on: LockCheck
        self.assertNotIn('false', load)

    def test_return_lock_follows_the_setting(self):
        self.assertIn('LockPolicy.lockOnReturn(', self.app)
        self.assertNotRegex(self.app, r'> 60 \{ locked = true \}', 'the 60-second lock must follow the setting')

    def test_turning_off_goes_through_face_id(self):
        body = self.app[self.app.index('func setRequireFaceID'):]
        body = body[:body.index('\n    }\n') + 6]
        self.assertIn('evaluatePolicy(.deviceOwnerAuthentication', body)
        self.assertIn('LockPolicy.afterToggle(', body)
        self.assertIn('LockPolicy.afterSave(', body)

    def test_only_the_switch_writes_the_setting(self):
        ios = ROOT / 'ios'
        writers = [p.relative_to(ROOT).as_posix() for p in ios.rglob('*.swift') if re.search(r'LockSetting\.save\(', p.read_text(encoding='utf-8'))]
        self.assertEqual(writers, ['ios/ZookMobile/App.swift'])
        self.assertEqual(len(re.findall(r'LockSetting\.save\(', self.app)), 1, 'saved from one place only: the switch, after the rules')


if __name__ == '__main__': unittest.main()
