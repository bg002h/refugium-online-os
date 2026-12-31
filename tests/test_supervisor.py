"""No real network, storage, services or power operations."""
import asyncio
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'image/app'))
import controller
import explorer

PAGE = 'https://blockstream.info/signet/tx/'


class Supervisor(unittest.IsolatedAsyncioTestCase):
    async def test_interrupted_broadcast(self):
        app=controller.Appliance()
        app.mode='tor'
        proc=Mock()
        with patch.object(controller,'launch',return_value=proc), patch.object(controller,'kill_group') as kill:
            for fault in (subprocess.TimeoutExpired(['worker'],140), (b'',None)):
                with self.subTest(fault=fault):
                    proc.communicate.side_effect=[fault]
                    with self.assertRaises(ValueError) as result:
                        await app.explorer({'command':'broadcast','confirm':'a'*64})
                    self.assertIn('may have been sent',str(result.exception))
                    self.assertIn(PAGE,str(result.exception))
                    self.assertFalse(app.workers)
                    kill.assert_called_with(proc)
            proc.communicate.side_effect=subprocess.TimeoutExpired(['worker'],140)
            with self.assertRaises(subprocess.TimeoutExpired):
                await app.explorer({'command':'compare'})

    def test_missing_receipt(self):
        with patch.object(explorer,'check',return_value={'txid':'a'*64}), \
             patch.object(explorer,'request',side_effect=OSError):
            with self.assertRaises(ValueError) as result:
                explorer.submit('0100','a'*64)
        self.assertIn(PAGE,str(result.exception))
        self.assertIn('another computer',str(result.exception))

    async def exercise(self, busy=False, poll=False, tidy=False):
        app=controller.Appliance()
        app.boot=Mock()
        app.explorers=Mock(stop=AsyncMock())
        app.explorers.poll.side_effect=[OSError('restart') if poll else None,None]
        events=[]
        def node(name):
            proc=Mock()
            proc.poll.return_value=None
            proc.wait.side_effect=lambda: events.append(name)
            return proc
        app.node=node('signet')
        app.mainnet.procs={name:node(name) for name in ['archive','satellite']}
        app.mount=app.mainnet.mounted=True
        def unmount(argv, **opts):
            self.assertEqual(argv[0],'umount')
            events.append(str(argv[1]))
            if busy and opts.get('check'):
                raise subprocess.CalledProcessError(32,argv)
            return subprocess.CompletedProcess(argv,32 if busy else 0)
        async def tick(_):
            if app.explorers.poll.call_count:
                app.stopping=True
        server=Mock(wait_closed=AsyncMock())
        with patch.object(asyncio,'start_unix_server',AsyncMock(return_value=server)), \
             patch.object(asyncio,'sleep',tick), patch.object(Path,'glob',return_value=iter(())), \
             patch('os.chown'), patch('os.chmod'), patch('os.open',side_effect=OSError), \
             patch('os.sync',side_effect=lambda: events.append('sync')), \
             patch.object(controller.browser,'tidy',side_effect=[OSError('tidy') if tidy else [],[]]) as clean, \
             patch('subprocess.run',side_effect=unmount), patch.object(controller.ctypes,'CDLL') as lib:
            lib.return_value.reboot.side_effect=lambda _: events.append('power')
            await asyncio.wait_for(app.start(), timeout=3)
        self.assertEqual(app.explorers.poll.call_count,2)
        self.assertEqual(clean.call_count,2)
        self.assertCountEqual(events[:3],['archive','satellite','signet'])
        self.assertEqual(events[3:],['sync','/mainnet','sync','/data','power'])

    async def test_busy_volumes(self):
        await self.exercise(busy=True)

    async def test_restart_failure(self):
        await self.exercise(poll=True)

    async def test_tidy_failure(self):
        await self.exercise(tidy=True)


if __name__=='__main__':
    unittest.main()
