#!/usr/bin/env python3
"""Use a private regression chain to test real signatures, fees and the HTTPS submission path."""
import argparse
import json
from pathlib import Path
import socket
import subprocess
import tempfile
from unittest.mock import patch

from test_services import Explorer, ROOT, TWO_READINGS_SCRIPT, explorer, two_readings_hex

# Core's address types: segwit, legacy and taproot.
KINDS = ('bech32', 'legacy', 'bech32m')


def test_each_kind_of_input_is_listed_and_sent(cli, fixture, miner):
    coins = {kind: cli('getnewaddress', '', kind, wallet=True) for kind in KINDS}
    # One transaction makes all three coins, so that none is spent to make another.
    cli('-named', 'sendmany', 'amounts=' + json.dumps({coin:2 for coin in coins.values()}), 'fee_rate=2', wallet=True)
    cli('generatetoaddress', '1', miner)
    for kind, coin in coins.items():
        spent, = json.loads(cli('listunspent', '1', '9999999', json.dumps([coin]), wallet=True))
        to = cli('getnewaddress', '', kind, wallet=True)
        change = cli('getrawchangeaddress', kind, wallet=True)
        raw = cli('createrawtransaction', json.dumps([{'txid':spent['txid'], 'vout':spent['vout']}]),
                  json.dumps({to:1}))
        options = {'add_inputs':False, 'fee_rate':2, 'changeAddress':change}
        funded = json.loads(cli('fundrawtransaction', raw, json.dumps(options), wallet=True))
        signed = json.loads(cli('signrawtransactionwithwallet', funded['hex'], wallet=True))
        assert signed['complete']
        tx = signed['hex']
        # The form with witness data has the marker 00 01 after the version.
        assert (tx[8:12] == '0001') == (kind != 'legacy'), kind
        shown = explorer.preview(tx)
        assert sorted(out['to'] for out in shown['outputs']) == sorted([to, change]), shown
        assert {'btc': '1.00000000', 'to': to} in shown['outputs'], shown
        with fixture.server(reply=shown['txid'].encode()) as seen:
            assert explorer.submit(tx, shown['txid']) == {'accepted_txid':shown['txid']}
        assert seen['body'] == tx.encode()
        print(f'PASS: {kind} input, both outputs listed, confirmed POST')


def test_two_readings_of_one_hex_list_the_one_that_the_node_checks(cli):
    tx = two_readings_hex()
    payee = json.loads(cli('decodescript', TWO_READINGS_SCRIPT))['address']
    checked, = json.loads(cli('testmempoolaccept', json.dumps([tx])))
    assert checked['allowed'] is False
    # Left to guess, Core shows another transaction than the one that it checks.
    assert json.loads(cli('decoderawtransaction', tx))['txid'] != checked['txid']
    # It spends no real coin, so only the step that checks it is replaced.
    with patch.object(explorer, 'check', return_value={'txid':checked['txid']}):
        shown = explorer.preview(tx)
    assert {'btc': '0.99000000', 'to': payee} in shown['outputs'], shown
    print('PASS: a hex with two readings lists the one that the node checks')


def exercise(bin_dir):
    if {name for _, name in socket.if_nameindex()} != {'lo'}:
        raise RuntimeError('Run this test inside a loopback-only network namespace')
    work = ROOT/'.work/tests'
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as td:
        common = ['-regtest', '-datadir='+td, '-rpcport=18219']
        node = subprocess.Popen([bin_dir/'bitcoind', *common, '-networkactive=0', '-listen=0',
                                 '-dnsseed=0', '-printtoconsole=0'], stdout=subprocess.DEVNULL)
        def cli(method, *params, wallet=False):
            prefix = [bin_dir/'bitcoin-cli', *common, '-rpcwait', '-rpcwaittimeout=15']
            if wallet:
                prefix += ['-rpcwallet=fixture']
            return subprocess.check_output([*prefix, method, *params], text=True, timeout=25).strip()
        try:
            cli('createwallet', 'fixture')
            address = cli('getnewaddress', wallet=True)
            cli('generatetoaddress', '101', address)
            raw = cli('createrawtransaction', '[]', json.dumps({address:1}))
            funded = json.loads(cli('fundrawtransaction', raw, json.dumps({'fee_rate':2}), wallet=True))
            signed = json.loads(cli('signrawtransactionwithwallet', funded['hex'], wallet=True))
            assert signed['complete']
            tx = signed['hex']
            production_rpc = explorer.rpc
            def local_rpc(method, *args):
                data = production_rpc(method, *args)
                if method == 'getblockchaininfo':
                    # This private chain can create test funds. Adapt only its network label.
                    info = json.loads(data)
                    assert info['chain'] == 'regtest' and not info['initialblockdownload']
                    info['chain'] = 'signet'
                    return json.dumps(info)
                return data
            Explorer.setUpClass()
            try:
                fixture = Explorer('test_confirmed_post_and_receipt')
                with patch.object(explorer, 'CLI', [bin_dir/'bitcoin-cli', *common]), \
                     patch.object(explorer, 'rpc', side_effect=local_rpc):
                    with fixture.assertRaises(ValueError), patch.object(explorer, 'request') as transport:
                        explorer.submit('0100', '0'*64)
                    transport.assert_not_called()
                    check = explorer.preview(tx)
                    assert check['fee_btc'] > 0 and check['vsize'] > 0
                    decoded = json.loads(cli('decoderawtransaction', tx))['vout']
                    assert len(check['outputs']) == len(decoded) == 2
                    assert {'btc': '1.00000000', 'to': address} in check['outputs']
                    with fixture.server(reply=check['txid'].encode()) as seen:
                        assert explorer.submit(tx, check['txid']) == {'accepted_txid':check['txid']}
                    assert seen['sni'] == 'blockstream.info'
                    assert seen['line'] == 'POST /signet/api/tx HTTP/1.1' and seen['body'] == tx.encode()
                    test_each_kind_of_input_is_listed_and_sent(cli, fixture, address)
                    test_two_readings_of_one_hex_list_the_one_that_the_node_checks(cli)
                assert json.loads(cli('getrawmempool')) == []
                print('PASS: real Core signature and fee validation, exact confirmed HTTPS POST, empty node mempool')
            finally:
                Explorer.tearDownClass()
        finally:
            node.terminate()
            node.wait(timeout=30)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bin_dir', type=Path, help='directory containing Bitcoin Core binaries')
    exercise(parser.parse_args().bin_dir.resolve())
