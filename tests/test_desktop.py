"""Local checks of the desktop start, its screens and its browser. No image is built or booted."""
import asyncio
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'image/app'))
import browser
import console
import controller
import dashboard
import desktop_session
import explorer
import firewall
import settings
import tips
import vm_session

NOW = 1_800_000_000
HOUR = 3600


CHECKING = 'Checking the desktop disk. This can take a few minutes.\n'


def sha(data):
    return hashlib.sha256(data).hexdigest()


class DesktopDisk(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.dir = Path(work.name)
        (self.dir/'bin').mkdir()
        self.right = b'desktop filesystem' * 1000
        (self.dir/'digest').write_text(f'{sha(self.right)} {len(self.right)}\n')

    def disk(self, name, data):
        path = self.dir/name
        path.write_bytes(data)
        return str(path)

    def find(self, *devices, script=None):
        # A stand-in for blkid lists plain files as the devices that carry the label.
        fake = self.dir/'bin/blkid'
        fake.write_text(script or '#!/bin/sh\n' + ''.join(f'echo {d}\n' for d in devices))
        fake.chmod(0o755)
        (self.dir/'bin/sleep').write_text('#!/bin/sh\n')
        (self.dir/'bin/sleep').chmod(0o755)
        for name in ('screen', 'notes'):
            (self.dir/name).unlink(missing_ok=True)
        (self.dir/'screen').touch()
        return subprocess.run([ROOT/'image/desktop-disk', self.dir/'digest', self.dir/'screen',
                               self.dir/'notes'], capture_output=True, text=True,
                              env={'PATH': f'{self.dir}/bin:/usr/sbin:/usr/bin:/sbin:/bin'}, timeout=30)

    def test_the_recorded_filesystem_is_used_with_or_without_padding(self):
        for data in (self.right, self.right + bytes(4096)):
            device = self.disk('right', data)
            found = self.find(device)
            self.assertEqual((found.returncode, found.stdout, found.stderr), (0, device+'\n', CHECKING))
            self.assertFalse((self.dir/'notes').exists())

    def test_the_serial_test_waits_for_the_disk_check(self):
        # Without KVM the first reply comes only after the whole desktop disk has been read.
        console_, clock = vm_session.Console.__new__(vm_session.Console), [0]
        console_.recent = []

        def call(command, timeout=20):
            clock[0] += timeout
            if clock[0] < 280:
                raise TimeoutError
            return {'mode': 'tor', 'node': {}}

        console_.call = call
        with patch.object(vm_session.time, 'monotonic', lambda: clock[0]):
            self.assertEqual(console_.ready()['mode'], 'tor')

    def test_another_disk_with_the_label_is_passed_over(self):
        other = self.disk('other', b'x' * len(self.right))
        device = self.disk('right', self.right)
        for order in ((other, device), (device, other)):
            self.assertEqual(self.find(*order).stdout, device+'\n')

    def test_the_right_disk_may_arrive_later(self):
        other, device = self.disk('other', b'short'), self.disk('right', self.right)
        count = self.dir/'count'
        found = self.find(script=f'#!/bin/sh\necho >> {count}\necho {other}\n'
                                 f'[ "$(wc -l < {count})" -lt 5 ] || echo {device}\n')
        self.assertEqual((found.returncode, found.stdout), (0, device+'\n'))
        # The other disk is read and reported once.
        note = f"{other} is named RO_DESKTOP but is not this image's disk. It is not used.\n"
        self.assertEqual(found.stderr, CHECKING + note)
        self.assertEqual((self.dir/'screen').read_text(), CHECKING + note)
        self.assertEqual((self.dir/'notes').read_text(), note)

    def test_no_match_stops_the_start(self):
        for devices in ((), (self.disk('other', b'x'),)):
            found = self.find(*devices)
            self.assertEqual((found.returncode, found.stdout), (1, ''))
            last = "This image's desktop disk was not found. The system does not start.\n"
            self.assertTrue(found.stderr.endswith(last))
            self.assertTrue((self.dir/'screen').read_text().endswith(last))

    def test_a_screen_that_cannot_be_written_does_not_stop_the_start(self):
        other, device = self.disk('other', b'x'), self.disk('right', self.right)
        self.find(other, device)
        found = subprocess.run([ROOT/'image/desktop-disk', self.dir/'digest', '/dev/full', '/dev/full'],
                               capture_output=True, text=True, timeout=30,
                               env={'PATH': f'{self.dir}/bin:/usr/sbin:/usr/bin:/sbin:/bin'})
        self.assertEqual((found.returncode, found.stdout), (0, device+'\n'))

    def test_init_uses_only_that_disk(self):
        init = (ROOT/'image/init').read_text()
        self.assertIn('desktop=$(/usr/lib/refugium-online/desktop-disk) || { sleep 15; exit 1; }', init)
        self.assertNotIn('blkid', init)

    def test_the_build_installs_it_with_the_digest_and_the_size(self):
        build = (ROOT/'scripts/build').read_text()
        self.assertIn('install -m0755 "$repo/image/desktop-disk" "$r/usr/lib/refugium-online/desktop-disk"\n', build)
        lines = re.search(r'    digest=.*\n    echo .*/etc/refugium-online/desktop"\n', build)[0]
        (self.dir/'etc/refugium-online').mkdir(parents=True)
        subprocess.run(['bash', '-euc', lines], check=True,
                       env={**os.environ, 'desktop_fs': self.disk('right', self.right), 'r': str(self.dir)})
        self.assertEqual((self.dir/'etc/refugium-online/desktop').read_text(), (self.dir/'digest').read_text())


class Tips(unittest.TestCase):
    def test_labels(self):
        for seconds, text in [(0, ''), (4*HOUR-1, ''), (4*HOUR, '4 hours old'), (48*HOUR-1, '47 hours old'),
                              (48*HOUR, '2 days old'), (1000*24*HOUR, '1,000 days old'), (-2*HOUR, ''),
                              (-2*HOUR-1, 'in the future')]:
            with self.subTest(seconds=seconds):
                self.assertEqual(tips.label(NOW-seconds, NOW), text)
        self.assertEqual(tips.label(None, NOW), '')

    def screen(self, notes=(), blocks=9_999_999, **ages):
        node = lambda name: {'blocks': blocks if name == 'satellite' else 9_999_999, 'peers': 6, 'time': ages.get(name, 0) and int(NOW-ages[name])
                             or NOW, 'initialblockdownload': False}
        state = {'mode': 'locked', 'uplink': 'eth0', 'node': node('signet'), 'peers': 9, 'index_height': 9_999_999,
                 'mainnet': {'archive': node('archive'), 'satellite': node('satellite'), 'radio_input': True,
                             'relay': {'state': 'following'}},
                 'disk_notes': list(notes), 'disk_free_bytes': {'mainnet': 2**40, 'signet': 2**33}}
        with patch.object(dashboard, 'datetime', wraps=dashboard.datetime) as clock:
            clock.now.return_value = dashboard.datetime.fromtimestamp(NOW, dashboard.timezone.utc)
            return dashboard.status_rows(state)

    def test_a_current_chain_has_no_mark(self):
        rows = self.screen()
        self.assertFalse([text for color, text in rows if color == '1;33'])

    def test_an_old_block_is_marked_on_its_own_row_and_explained_once(self):
        rows = self.screen(archive=9999*24*HOUR, signet=5*HOUR)
        marked = [text for color, text in rows if color == '1;33']
        self.assertEqual([text[:15] for text in marked], ['Mainnet archive', 'Signet test nod', 'An old block: t'])
        self.assertTrue(marked[0].endswith('  9,999 days old'))
        self.assertTrue(marked[1].endswith('  5 hours old'))
        self.assertLessEqual(max(len(text) for _, text in rows), 77)

    def test_a_node_without_blocks_is_not_old(self):
        rows = self.screen(blocks=0, satellite=9999*24*HOUR)
        self.assertFalse([text for color, text in rows if color == '1;33'])
        self.assertTrue([text for _, text in rows if text.startswith('Satellite mainnet') and
                         text.endswith('  no blocks yet')])

    def test_a_disk_that_was_passed_over_is_shown(self):
        note = "/dev/vdb is named RO_DESKTOP but is not this image's disk. It is not used."
        self.assertIn(('1;33', note), self.screen(notes=[note]))

    def test_a_clock_that_is_behind_is_named(self):
        marked = [text for color, text in self.screen(archive=-3*HOUR) if color == '1;33']
        self.assertEqual(marked[1], "This computer's clock is behind the blocks. Do not trust an age shown here.")

    def test_the_whole_screen_fits_its_window(self):
        height = int(re.search(r'-geometry 82x(\d+)', (ROOT/'image/desktop/session/open').read_text())[1])
        # draw() adds an empty line, the note on saved files and the key line.
        self.assertLessEqual(len(self.screen(archive=5*HOUR, signet=-3*HOUR)) + 3, height)


class Console(unittest.TestCase):
    def test_a_checked_transaction_names_every_payment(self):
        lines = console.payment({'txid': 'a'*64, 'fee_btc': 1.41e-06, 'vsize': 141, 'outputs': [
            {'btc': '0.50000000', 'to': 'tb1qone'}, {'btc': '0.00000000', 'to': 'no address (null\x1bdata)'}],
            'more_outputs': {'count': 1234, 'btc': '2.00000000'}})
        self.assertEqual(lines, [
            'This transaction pays:',
            '  0.50000000 BTC to tb1qone',
            '  0.00000000 BTC to no address (null data)',
            '  and 2.00000000 BTC to 1,234 more outputs that are not listed',
            'Fee 0.00000141 BTC. Compare every address and amount before you send.'])

    def test_the_explorer_answers_a_preview_with_the_payments(self):
        with patch.object(explorer, 'check', return_value={'txid': 'a'*64}), \
                patch.object(explorer, 'outputs', return_value={'outputs': []}), \
                patch.object(explorer.sys, 'stdin', io.StringIO('{"command":"preview","raw":"0100"}')), \
                contextlib.redirect_stdout(io.StringIO()) as shown:
            self.assertEqual(explorer.main(), 0)
        self.assertEqual(json.loads(shown.getvalue()), {'txid': 'a'*64, 'outputs': []})

    def test_payments_come_before_the_question(self):
        reply = {'txid': 'a'*64, 'fee_btc': 0.0001, 'vsize': 141, 'outputs': [{'btc': '0.5', 'to': 'tb1qone'}]}
        source = ('import asyncio,sys,json;sys.path.insert(0,sys.argv[1]);import console\n'
                  'async def call(command,**f): return json.loads(sys.argv[2])\n'
                  'console.call=call;asyncio.run(console.console())')
        done = subprocess.run([sys.executable, '-B', '-c', source, ROOT/'image/app', json.dumps(reply)],
                              input='broadcast\n0100\n.\nno\n', capture_output=True, text=True, timeout=20)
        text = done.stdout
        self.assertEqual(done.stderr, '')
        self.assertLess(text.index('0.5 BTC to tb1qone'), text.index('Type send followed by'))
        self.assertIn('\n' + json.dumps({k: v for k, v in reply.items() if k != 'outputs'}) + '\n', text)
        self.assertIn('Files in the home folder vanish at power-off. Text can leave only through the\n'
                      'clipboard, in a session that was started with --clipboard.\n', text)

    def test_the_local_user_may_scan_and_decode_on_signet(self):
        conf = (ROOT/'image/bitcoin.conf').read_text()
        allowed = re.search(r'^rpcwhitelist=__cookie__:(.*)$', conf, re.M)[1].split(',')
        self.assertLessEqual({'decoderawtransaction', 'scantxoutset'}, set(allowed))
        self.assertFalse({'sendrawtransaction', 'stop', 'createwallet', 'loadwallet'} & set(allowed))


class Browser(unittest.TestCase):
    def test_its_own_user_and_no_access_to_the_node(self):
        build = (ROOT/'scripts/build').read_text()
        self.assertIn(f' browser:{settings.BROWSER};', build)
        ids = re.findall(r'\b[a-z-]+:(9\d\d)\b', build)
        self.assertEqual(len(ids), len(set(ids)))
        with patch.object(firewall, 'Path') as path:
            path.return_value.exists.return_value = True
            rules = firewall.rules(None, False)
        lines = [line for line in rules.splitlines() if str(settings.BROWSER) in line]
        self.assertEqual(len(lines), 1)
        self.assertIn('tcp dport { 8080, 8081 } accept', lines[0])

    def test_only_the_two_pages_open_and_only_as_that_user(self):
        with tempfile.TemporaryDirectory() as work:
            cookie = Path(work)/'cookie'
            with patch.multiple(browser, XAUTHORITY=cookie, LOG=Path(work)/'log'), \
                    patch.object(browser.subprocess, 'Popen') as popen:
                with self.assertRaisesRegex(ValueError, 'not running'):
                    browser.start('esplora')
                cookie.touch()
                for page in ('http://127.0.0.1:38332/', '', None):
                    with self.assertRaisesRegex(ValueError, 'Unknown page'):
                        browser.start(page)
                popen.assert_not_called()
                browser.start('mempool')
        argv, options = popen.call_args
        self.assertEqual(argv[0], [browser.FIREFOX, '--new-window', 'http://127.0.0.1:8081/'])
        self.assertEqual((options['user'], options['group'], options['extra_groups']),
                         (settings.BROWSER, settings.BROWSER, []))
        self.assertNotIn('operator', json.dumps(options['env']))
        self.assertEqual((options['cwd'], options['env']['HOME'], options['env']['XDG_RUNTIME_DIR'],
                          options['env']['XAUTHORITY']),
                         (browser.HOME, str(browser.HOME), str(browser.RUNTIME), str(cookie)))
        self.assertEqual(options['stdout'].name, str(Path(work)/'log'))

    def test_a_long_log_is_cut_and_closed_browsers_are_dropped(self):
        ended, open_ = (subprocess.Popen(['sleep', time]) for time in ('0', '30'))
        self.addCleanup(open_.wait)
        self.addCleanup(open_.kill)
        ended.wait()
        with tempfile.TemporaryDirectory() as work, patch.object(browser, 'LOG', Path(work)/'log'):
            self.assertEqual(browser.tidy([ended, open_]), [open_])
            for size, left in ((512*1024, 512*1024), (512*1024+1, 0)):
                browser.LOG.write_bytes(b'x'*size)
                browser.tidy([])
                self.assertEqual(browser.LOG.stat().st_size, left)

    def ask(self, appliance, **message):
        async def talk():
            ours, theirs = socket.socketpair()
            reader, writer = await asyncio.open_unix_connection(sock=ours)
            writer.write(json.dumps(message).encode() + b'\n')
            await appliance.handle(*await asyncio.open_unix_connection(sock=theirs))
            reply = json.loads(await reader.readline())
            writer.close()
            return reply
        with patch.object(controller, 'OPERATOR', os.geteuid()):
            return asyncio.run(talk())

    def test_the_supervisor_starts_it(self):
        with patch.object(controller, 'Explorers'), patch.object(controller, 'Path') as path, \
                patch.object(controller.browser, 'start', return_value='child') as start:
            path.return_value.exists.return_value = True
            desktop = controller.Appliance()
            path.return_value.exists.return_value = False
            serial = controller.Appliance()
            self.assertEqual(self.ask(desktop, command='browse', page='esplora'), {'page': 'esplora'})
            self.assertEqual(desktop.browsers, ['child'])
            self.assertEqual(self.ask(serial, command='browse', page='esplora'),
                             {'error': 'This build has no desktop'})
            start.assert_called_once_with('esplora')

    def test_the_desktop_prepares_it_and_closes_the_test_extension(self):
        text = (ROOT/'image/app/desktop_session.py').read_text()
        self.assertLess(text.index('browser.prepare(auth, cache)'), text.index("'/usr/lib/xorg/Xorg'"))
        self.assertIn("'-noreset','-tst',", text)

    @unittest.skipUnless(os.geteuid() == 0, 'changes owners')
    def test_its_folders_are_closed_to_others(self):
        with tempfile.TemporaryDirectory() as work:
            work = Path(work)
            (work/'auth').write_bytes(b'cookie')
            (work/'loaders').write_bytes(b'loaders')
            with patch.multiple(browser, HOME=work/'home', RUNTIME=work/'run', XAUTHORITY=work/'own'):
                for _ in range(2):
                    browser.prepare(work/'auth', work/'loaders')
            for path, mode in ((work/'home', 0o700), (work/'run', 0o700), (work/'own', 0o400)):
                self.assertEqual((path.stat().st_uid, path.stat().st_mode & 0o777), (settings.BROWSER, mode))
            self.assertEqual((work/'own').read_bytes(), b'cookie')

    def test_a_second_click_can_reach_the_open_window(self):
        # Firefox passes the address of a second click over the session bus.
        self.assertEqual(browser.environment()['DBUS_SESSION_BUS_ADDRESS'], browser.BUS)
        text = (ROOT/'image/app/desktop_session.py').read_text()
        self.assertLess(text.index('bus = browser.bus()'), text.index("'/usr/lib/xorg/Xorg'"))

    def test_the_bus_is_the_browsers_own_at_the_address_firefox_gets(self):
        with patch.object(browser.subprocess, 'Popen') as popen:
            browser.bus()
        (argv,), options = popen.call_args
        self.assertEqual(argv[-1], '--address=' + browser.environment()['DBUS_SESSION_BUS_ADDRESS'])
        self.assertEqual([options[key] for key in ('user', 'group', 'extra_groups', 'umask')],
                         [browser.BROWSER, browser.BROWSER, [], 0o077])

    def test_the_desktop_starts_without_the_browser_bus(self):
        # The whole session start runs, with its fixed paths moved into a work folder.
        ended = subprocess.Popen(['true'])
        ended.wait()
        for case in ('the bus runs', 'the bus ends early', 'the bus does not start'):
            with self.subTest(case), tempfile.TemporaryDirectory() as work:
                for folder in ('run', 'var/lib', 'tmp'):
                    (Path(work)/folder).mkdir(parents=True)
                running, server, ran = unittest.mock.MagicMock(), unittest.mock.MagicMock(), []
                server.poll.return_value = None

                def popen(argv, **options):
                    if argv[0] != '/usr/bin/dbus-daemon':
                        return server
                    if case == 'the bus does not start':
                        raise FileNotFoundError(2, 'No such file or directory', argv[0])
                    return running if case == 'the bus runs' else ended

                with patch.object(desktop_session, 'Path', lambda path: Path(work + str(path))), \
                        patch.object(desktop_session.subprocess, 'Popen', popen), \
                        patch.object(desktop_session.subprocess, 'run', lambda argv, **o: ran.append(argv[0])), \
                        patch.object(desktop_session.os, 'chown'), patch.object(desktop_session.time, 'sleep'), \
                        patch.object(desktop_session.grp, 'getgrnam'), patch.object(browser, 'prepare'), \
                        contextlib.redirect_stderr(io.StringIO()) as said:
                    desktop_session.main()
                self.assertIn('/usr/bin/dbus-run-session', ran)
                server.wait.assert_called_once_with()
                self.assertEqual(running.method_calls,
                                 [unittest.mock.call.terminate(), unittest.mock.call.wait()]
                                 if case == 'the bus runs' else [])
                self.assertEqual('The browser bus did not start' in said.getvalue(),
                                 case == 'the bus does not start')

    def test_the_launchers_ask_the_supervisor(self):
        text = (ROOT/'image/desktop/session/open').read_text()
        self.assertNotIn('firefox', text)
        self.assertIn('console.py --browse "$1"', text)

    def test_a_refusal_is_printed(self):
        async def refuse(command, **fields):
            self.assertEqual((command, fields), ('browse', {'page': 'esplora'}))
            return {'error': 'The desktop is not running'}
        with patch.object(console, 'call', refuse), patch.object(sys, 'stderr') as stderr:
            self.assertEqual(asyncio.run(console.browse('esplora')), 1)
        self.assertIn('The desktop is not running', ''.join(c.args[0] for c in stderr.write.call_args_list))


class TestKeys(unittest.TestCase):
    def test_the_default_dock_has_no_key_launcher(self):
        self.assertNotIn('pubkeys', (ROOT/'image/desktop/session/tint2rc').read_text())

    def test_a_test_build_puts_the_launcher_before_terminal(self):
        text = (ROOT/'image/desktop/session/session').read_text()
        command = re.search(r'    sed "s\|\^launcher_item_app.*?"\$panel"\n', text, re.S)[0]
        with tempfile.TemporaryDirectory() as work:
            panel = Path(work)/'tint2rc'
            subprocess.run(['sh', '-euc', command], check=True,
                           env={**os.environ, 'desktop': str(ROOT/'image/desktop/session'), 'panel': str(panel)})
            items = [line.rsplit('/', 1)[1] for line in panel.read_text().splitlines()
                     if line.startswith('launcher_item_app')]
        self.assertEqual(items, ['status.desktop', 'esplora.desktop', 'mempool.desktop', 'wallet.desktop',
                                 'pubkeys.desktop', 'refugium-terminal.desktop'])

    def test_the_payload_without_keys_has_no_launcher_for_them(self):
        payload = (ROOT/'scripts/desktop-payload').read_text()
        line = re.search(r'^if \[\[ -n \$keys \]\]; then install .*$', payload, re.M)[0]
        for given, left in ((False, []), (True, ['pubkeys', 'pubkeys.desktop'])):
            with tempfile.TemporaryDirectory() as work:
                apps, keys = Path(work)/'apps', Path(work)/'keys'
                apps.mkdir()
                (apps/'pubkeys.desktop').touch()
                keys.touch()
                subprocess.run(['bash', '-euc', line], check=True,
                               env={**os.environ, 'keys': str(keys) if given else '', 'apps': str(apps)})
                self.assertEqual(sorted(os.listdir(apps)), left)

    def test_the_payload_takes_keys_only_by_name(self):
        with tempfile.TemporaryDirectory() as work:
            old = subprocess.run([ROOT/'scripts/desktop-payload', work, '/bin/sh', '/bin/sh', f'{work}/out.ext4'],
                                 capture_output=True, text=True)
            self.assertEqual((old.returncode, old.stderr),
                             (2, 'Usage: desktop-payload INPUTS MR-GUI OUTPUT [--test-keys FILE]\n'))
            self.assertEqual(os.listdir(work), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
