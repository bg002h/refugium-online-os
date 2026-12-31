# Refugium Online OS

> [!CAUTION]
> **Do not use this system image. You can lose bitcoin and privacy.**
>
> This is an unfinished engineering preview of a system that runs Bitcoin nodes. It has not been audited, it has known, unfixed defects and more that nobody has
> found yet, and its images are not signed. Do not trust it to hide your traffic or to show you a true balance. There is no support and
> no promise that anything works.
>
> - Never enter a real seed phrase, private key or passphrase.
> - Never use it with a wallet that holds real bitcoin.
> - Test coins on signet only.
>
> The source is public so that it can be read, not so that it can be used.

> **Not version 1 yet.** This software has not reached v1 and has not been
> formally released. Every version published so far is an early build, including
> those that GitHub or this page calls a release. Backward compatibility is not
> guaranteed: a later build may change commands, file formats and card formats,
> and may not read what an earlier one made. Nor is it guaranteed that the
> software and its downloads stay available.

Run an unpruned Bitcoin Core mainnet archive, a pruned Blockstream Satellite mainnet receiver and a separate public signet test node. The signet console can compare a local block with Blockstream and submit an already signed signet transaction. The image boots with **all outbound traffic blocked**. A local operator can enable Tor or cut off an active session. The separate offline signing project is named **refugium-offline-os**.

## Run the VM

The first target is x86-64 Linux with QEMU and OVMF firmware. The desktop build opens an Openbox session. From the repository root, use the boot image produced by the build below.

```sh
scripts/run .work/refugium-online-os.img .work/instance --gui
```

The launcher creates private firmware variables and two persistent sparse disks. The signet disk is 8 GiB. The mainnet disk defaults to 4096 GiB of logical capacity and grows as it fills. It holds the chain (more than 850 GB) and, with the desktop, the explorer index (more than 1.3 TB, and about twice that free while it is built). The host needs that much real free space, and more each year. If this disk is full, both mainnet nodes stop. To enlarge the disk of an older instance, power it off and run `truncate -s 4096G .work/instance/mainnet.ext4`, `e2fsck -fp .work/instance/mainnet.ext4` and `resize2fs .work/instance/mainnet.ext4` on the host. For short VM tests, `--mainnet-size-gib 8` sets the size of a **new** disk. Existing disks retain their contents and size. All three nodes start at genesis on an empty instance. At start the image uses its desktop disk only if the disk's SHA-256 is the one recorded at build; this check reads the whole desktop disk and takes a while. The desktop opens Node status in a terminal. It shows chain heights, block times, explorer index readiness, satellite reception, free disk space and outbound policy. A node whose last block is four hours old or more is marked with the age, because it is behind the chain: do not judge a time lock by its height. Press Enter for the command console and type `screen` to return. The serial console is also available in headless mode.

In Terminal, use `locate mr-gui` to find files by name. The desktop builds a private plocate index when it starts. After creating or moving a file, run `updatedb` to refresh it as the operator.

The graphical VM uses a 1920 × 1080 guest desktop. The viewer scales it to fit its window, and mr-gui opens maximized above the dock.

For a test session with two-way text copy and paste, add `--clipboard` to the graphical launch command. For example, `scripts/run .work/refugium-online-os.img .work/instance --sealed --gui --clipboard` starts with the Internet adapter disconnected. The clipboard uses a local virtual serial port. While sharing is on, guest apps can read text copied on the host, and guest text copied to the host can enter its clipboard history. Sharing defaults to off on each launch. In graphical apps use Ctrl+C and Ctrl+V. In the guest Terminal, select text and use Ctrl+Shift+C to copy or Ctrl+Shift+V to paste.

The 64-pixel bottom dock opens **Node status**, **Esplora**, **mempool.space**, **mr-gui** (the blue Bitcoin shield), and **Terminal**, in that order. Terminal opens an interactive Bash shell in the operator’s home directory. Both explorers run locally against the mainnet archive and share one electrs index. Firefox shows its welcome dialog on first use in a fresh session. The local pages open while the VM is sealed. Historical block and transaction lookups require the node to finish initial sync and electrs to index the blocks. The archive runs in blocks-only mode, so the live fee and mempool displays have limited data. Mining statistics, fiat prices and Lightning are disabled in this preview.

Firefox runs as its own user. By itself it cannot open the operator's files or the signet cookie, and it reaches only the two local pages. It shares the screen with the other windows, so a fault in it could still read what they show, change it, read the clipboard, and type into Terminal. What Firefox saves is in its own home folder, which the operator cannot open.

mr-gui reads the local signet cookie. The nodes have their wallets disabled. They cannot find or spend mainnet coins: this system is not a place to recover a wallet. In Terminal, `bitcoin-cli -signet scantxoutset start` with a list of descriptors finds signet coins without a node wallet.

**Files in the home folder are gone at power-off.** That includes an approval or a wallet file that mr-gui saved there. The only way out is the text clipboard, and only in a session that was started with `--clipboard`. Decide this before you start: it cannot be switched on later.

A test build can carry public keys: see [Build](#build). Its dock then also has **Test public keys**, before Terminal, which opens the file at `~/pubkeys` in Mousepad.

| Command | Result |
| --- | --- |
| `screen` | Opens the live status screen. |
| `status` | Shows Tor state, each node’s chain height and peers, satellite input activity and block transfer status. |
| `connect` | Allows the fixed Bitcoin and Blockstream paths through Tor. Bootstrap and initial sync take time. |
| `compare` | Reads Blockstream’s signet tip and compares hashes at the lower of the local and explorer heights. A partial sync can agree at that earlier height. |
| `broadcast` | Accepts signed transaction hex in short lines, terminated by a line containing a period. The synced local node checks it and shows each address and amount that it pays, the fee, the virtual size and the transaction ID. To submit, enter `send` and the full displayed ID. If the result is unclear, the transaction may have been sent. Before retrying, on another computer open `https://blockstream.info/signet/tx/` followed by the full transaction ID. This shares the ID with the explorer. |
| `lock` | Closes Ethernet and IP egress, brings the uplink down and stops Tor and active explorer requests. Local node queries continue. |
| `poweroff` | Cuts the network and stops all three nodes cleanly. |

For an entire session without network hardware, start with `scripts/run IMAGE STATE --sealed`. For an immediate, persistent cutoff controlled **outside** the guest, run the following on the host. Use the same state directory as the launcher.

```sh
scripts/gate seal .work/instance
```

This removes the running QEMU network backend. Later boots omit the virtual adapter. After powering off, `scripts/gate arm .work/instance` permits the next boot to have an adapter. It still starts locked and requires a fresh `connect`. The guest cannot override a host seal. A cutoff stops new traffic and cannot retract a previously transmitted transaction.

## Renew the mainnet peers

The mainnet archive asks only the six onion peers in `image/mainnet-peers`. If none of them answers any more, its height stands still and Node status marks its block as old. To renew them, open [`contrib/seeds/nodes_main.txt`](https://github.com/bitcoin/bitcoin/blob/master/contrib/seeds/nodes_main.txt) in the Bitcoin Core source, pick six lines that end in `.onion:8333`, and put them in `image/mainnet-peers`, one on a line and without the text after `#`. Then build the image again and start it with the same state directory. The chain is kept.

## Receive mainnet blocks with the Internet sealed

Keep the guest sealed for an entire session with `--sealed` or use the host gate during an outage. On the host, connect your already configured receiver’s demodulated IPv4 multicast stream to the running VM. Substitute its local interface address and the expected source address.

```sh
scripts/radio .work/instance --interface RECEIVER_INTERFACE_IPV4 --source GROUND_STATION_IPV4
```

The adapter listens for `239.0.0.2:4434` and carries datagrams into the VM through a one-way virtual serial port. The receiver decodes blocks into its own 2048 MiB prune target. The archive retrieves missing blocks locally and validates each one using Bitcoin Core. Signet has its own chain. `status` shows each mainnet tip and seconds since the last input datagram. A null age means no datagram has arrived this boot. A recent datagram alone cannot establish that new blocks are being decoded.

If the archive needs a block the receiver has already pruned, status gives the missing height. Restore independently validated archive history or explicitly enable Tor for catch-up. A receiver and archive that start together can retain the blocks the receiver later prunes. The physical receiver, reception and regional broadcast availability are operator inputs. [Blockstream receiver guide](https://blockstream.github.io/satellite/doc/bitcoin.html)

## What can leave

The operator can run `ping -V` in Terminal to check the installed version. With the firewall active, `ping -4 -n -c 1 -W 1 127.0.0.1` should report one packet transmitted and zero received. In a sealed VM an external IPv4 destination has no route.

Only Tor can open a public IPv4 TCP connection, on port 443. The virtual gateway also needs local ARP. The two Core processes have separate private proxies. Signet can request nine pinned peers on port 38333. The mainnet archive can request six pinned onion peers on port 8333. A separate private socket takes the explorer only to `blockstream.info:443`. HTTPS verifies the hostname and certificate, and the client has three operations on the signet API. The guest browser can reach the two local explorer frontends. Its firewall policy denies direct Internet and Tor access. Bitcoin RPC listens on loopback, the nodes disable wallets, and the guest has no DNS client service. Public signet peer availability and Tor exit access can change. Operator time comes from the VM clock.

The host, guest kernel and packaged services are trusted. Application allowlists constrain destinations and operations. They do not inspect every possible use of data inside permitted Bitcoin messages. Use the host seal or start without an adapter to stop Internet transmission. Omit `--clipboard` to keep clipboard text within each desktop. The [spec](design/spec.md) records the trust boundary and upstream protocol references.

## Build

Build on x86-64 Linux with Python 3, patch, bash, GNU make and coreutils, gcc, binutils, bc, bison, flex, Perl, pkg-config, OpenSSL and libelf development files. The image tools include bubblewrap with user namespaces, curl, tar, gzip, xz, zstd, GNU cpio, dosfstools and mtools. Running and testing also use QEMU, OVMF, OpenSSL and e2fsprogs.

```sh
scripts/fetch
JOBS=8 scripts/kernel
JOBS=6 scripts/receiver
scripts/desktop-fetch
scripts/desktop-payload .work/desktop/inputs /path/to/mr-gui .work/desktop.ext4
scripts/build .work/inputs .work/kernel/arch/x86/boot/bzImage .work/refugium-online-os.img .work/inputs/bitcoin-satellite .work/desktop.ext4
```

The desktop fetcher downloads the two approved 64-pixel Buuf icons for Node status and Terminal and checks their SHA-256 digests. The guest includes the artist’s credit and redistribution terms. The icons may not be used commercially without the artist's permission. [Buuf artwork notice](image/desktop/buuf-credits.txt) · [Third-party licences](THIRD-PARTY-LICENSES.md)

The desktop payload builder also needs the libvips CLI with SVG support (Ubuntu package `libvips-tools`), ImageMagick, glib-compile-schemas, update-mime-database and a Noble-compatible x86-64 mr-gui executable. For a test build only, add `--test-keys FILE` to put a file of public test keys on the desktop. Coins sent to those keys belong to whoever knows the test seeds, and anyone with the image can read the file. The boot image records the SHA-256 of the desktop filesystem, so build the boot image again after a new payload. Omit the final desktop filesystem argument from the build command for a serial appliance. The fetcher checks the Ubuntu Base, Linux, Bitcoin Core and Bitcoin Satellite archives and the locked Noble packages. The receiver builds without a wallet in an isolated, networkless Noble toolchain. Its build applies the IPv4 multicast patch required by the appliance kernel. Image assembly runs without mounting or writing a raw host device. Use a new output path for a subsequent build.

## Acceptance

```sh
python3 -B tests/test_services.py
python3 -B tests/test_blockrelay.py
python3 -B tests/test_desktop.py
tests/isolated-network .work/refugium-online-os.img .work/network-test
```

The [desktop acceptance record](evidence/desktop.md) covers the launchers, clipboard, local explorer services and firewall. The [three-node acceptance record](evidence/satellite.md) includes the sealed receiver test and its replay instructions. The [signet acceptance record](evidence/acceptance.md) covers the earlier signet checkpoint. The [plan](design/plan.md) gives the review order. Large boot images, operator state and captures are local artifacts outside Git. This is a VM engineering preview for independent review. Bare hardware, Secure Boot signing and a distribution update mechanism are outside this checkpoint.

## Licence

At your option, the [MIT License](LICENSE) or the [Unlicense](UNLICENSE): SPDX `MIT OR Unlicense`. This covers this repository's own code and text. It does not cover other people's work: the Buuf icons ([their terms](THIRD-PARTY-LICENSES.md)), the Blockstream mark, the programs that a patch here is for, and every package that goes into an image keep their own licences and rights.
