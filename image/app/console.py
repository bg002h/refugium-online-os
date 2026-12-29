"""Local console. Commands are sent to the supervisor over a protected Unix socket."""
import asyncio
import json
import os
import sys

from dashboard import watch_status
from settings import CONTROL
from explorer import MAX_HEX


MENU = 'screen  status  connect  lock  compare (signet)  broadcast (signet)  poweroff'
BANNER = f'''Refugium Online OS | command console
{MENU}
The nodes here hold no wallets. They cannot find or spend mainnet coins.
Files in the home folder vanish at power-off. Text can leave only through the
clipboard, in a session that was started with --clipboard.'''


async def call(command, **fields):
    reader, writer = await asyncio.open_unix_connection(CONTROL, limit=1_000_000)
    try:
        writer.write(json.dumps(dict(command=command, **fields)).encode() + b'\n')
        await writer.drain()
        return json.loads(await reader.readline())
    finally:
        writer.close()
        await writer.wait_closed()


def payment(result):
    """The lines that say where a checked transaction pays."""
    lines = ['This transaction pays:']
    lines += [f'  {row["btc"]} BTC to {row["to"]}' for row in result['outputs']]
    more = result.get('more_outputs')
    if more:
        lines.append(f'  and {more["btc"]} BTC to {more["count"]:,} more outputs that are not listed')
    lines.append(f'Fee {result["fee_btc"]:.8f} BTC. Compare every address and amount before you send.')
    # Keep control characters off the screen.
    return [''.join(c if c.isprintable() else ' ' for c in line) for line in lines]


async def console():
    terminal = asyncio.StreamReader(limit=MAX_HEX+64)
    loop = asyncio.get_running_loop()
    await loop.connect_read_pipe(lambda: asyncio.StreamReaderProtocol(terminal), sys.stdin)

    async def line():
        data = await terminal.readline()
        if not data:
            raise EOFError
        return data.decode().strip()

    async def show(command, **fields):
        try:
            result = await call(command, **fields)
            print(json.dumps(result, sort_keys=True), flush=True)
        except (OSError, ValueError) as error:
            print(f'Control unavailable: {error}', flush=True)

    pending = set()
    if '--screen' in sys.argv or (os.isatty(0) and os.ttyname(0) == '/dev/tty1'):
        await watch_status(call, terminal)
    print(BANNER, flush=True)
    while True:
        try:
            command = await line()
            if command == 'screen':
                await watch_status(call, terminal)
                print(BANNER, flush=True)
            elif command in ('status', 'connect', 'lock', 'poweroff'):
                await show(command)
            elif command == 'compare':
                task = asyncio.create_task(show(command))
                pending.add(task)
                task.add_done_callback(pending.discard)
            elif command == 'broadcast':
                print('Paste signed signet transaction hex in short lines. End with a period on its own line. Type lock to cancel and cut traffic.', flush=True)
                parts, length = [], 0
                while True:
                    part = await line()
                    if part == 'lock':
                        await show('lock')
                        break
                    if part == '.':
                        raw = ''.join(parts)
                        result = await call('preview', raw=raw)
                        if 'txid' in result:
                            print('\n'.join(payment(result)), flush=True)
                        print(json.dumps({k: v for k, v in result.items() if k not in ('outputs', 'more_outputs')}),
                              flush=True)
                        if 'txid' in result:
                            print('Type send followed by the full transaction ID, or lock to cancel and cut traffic.', flush=True)
                            confirmation = await line()
                            if confirmation == 'lock':
                                await show('lock')
                            elif confirmation == 'send ' + result['txid']:
                                task = asyncio.create_task(show('broadcast', raw=raw, confirm=result['txid']))
                                pending.add(task)
                                task.add_done_callback(pending.discard)
                            else:
                                print('Cancelled', flush=True)
                        break
                    length += len(part)
                    if length > MAX_HEX:
                        print('Transaction too large', flush=True)
                        break
                    parts.append(part)
            elif command:
                print(MENU, flush=True)
        except EOFError:
            return
        except (ValueError, OSError) as error:
            print(str(error), flush=True)


async def browse(page):
    result = await call('browse', page=page)
    if 'error' in result:
        print(result['error'], file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    if sys.argv[1:2] == ['--browse']:
        sys.exit(asyncio.run(browse(sys.argv[2])))
    asyncio.run(console())
