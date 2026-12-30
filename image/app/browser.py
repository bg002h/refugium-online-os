"""The desktop browser runs as its own user, apart from the wallet and its files."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

from settings import BROWSER

FIREFOX = '/opt/refugium-desktop/firefox/firefox'
HOME = Path('/home/browser')
RUNTIME = Path('/run/browser')
BUS = f'unix:path={RUNTIME}/bus'
LOG = Path('/run/log/browser')
XAUTHORITY = Path('/run/refugium-xauthority-browser')
PAGES = {'esplora': 'http://127.0.0.1:8080/', 'mempool': 'http://127.0.0.1:8081/'}


def prepare(xauthority, pixbuf_loaders):
    """Give the browser user its folders and its own copy of the display cookie."""
    for folder in (HOME, RUNTIME):
        folder.mkdir(parents=True, exist_ok=True)
        os.chown(folder, BROWSER, BROWSER)
        os.chmod(folder, 0o700)
    (RUNTIME/'pixbuf-loaders').write_bytes(Path(pixbuf_loaders).read_bytes())
    os.chmod(RUNTIME/'pixbuf-loaders', 0o644)
    XAUTHORITY.touch(mode=0o600)
    shutil.copyfile(xauthority, XAUTHORITY)
    os.chown(XAUTHORITY, BROWSER, BROWSER)
    os.chmod(XAUTHORITY, 0o400)


def environment():
    return {'PATH': '/usr/local/bin:/usr/bin:/bin', 'HOME': str(HOME), 'USER': 'ro-browser',
            'LOGNAME': 'ro-browser', 'LANG': 'C.UTF-8', 'DISPLAY': ':0', 'XAUTHORITY': str(XAUTHORITY),
            'XDG_RUNTIME_DIR': str(RUNTIME), 'XDG_SESSION_TYPE': 'x11', 'XDG_CURRENT_DESKTOP': 'Openbox',
            'DBUS_SESSION_BUS_ADDRESS': BUS, 'LIBGL_ALWAYS_SOFTWARE': '1', 'GDK_BACKEND': 'x11',
            'GDK_PIXBUF_MODULE_FILE': str(RUNTIME/'pixbuf-loaders'), 'NO_AT_BRIDGE': '1',
            'GSETTINGS_BACKEND': 'memory'}


def bus():
    """Firefox gives the address of a second click to its open window over this private bus."""
    try:
        return subprocess.Popen(['/usr/bin/dbus-daemon', '--session', '--nofork', '--nopidfile', f'--address={BUS}'],
                                user=BROWSER, group=BROWSER, extra_groups=[], cwd=HOME, umask=0o077,
                                env={'PATH': '/usr/bin:/bin', 'HOME': str(HOME), 'XDG_RUNTIME_DIR': str(RUNTIME)},
                                stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as error:
        # The desktop and the first explorer window do not need the bus.
        print(f'The browser bus did not start, so a second explorer window will not open: {error}',
              file=sys.stderr, flush=True)
        return None


def start(page):
    """Open one of the two local explorers. The caller is the supervisor."""
    if page not in PAGES:
        raise ValueError('Unknown page')
    if not XAUTHORITY.is_file():
        raise ValueError('The desktop is not running')
    with LOG.open('ab') as log:
        return subprocess.Popen([FIREFOX, '--new-window', PAGES[page]], user=BROWSER, group=BROWSER,
                                extra_groups=[], cwd=HOME, env=environment(), umask=0o077,
                                start_new_session=True, close_fds=True, stdin=subprocess.DEVNULL,
                                stdout=log, stderr=log)


def tidy(children):
    """Keep the log small and return the browsers that still run."""
    if LOG.exists() and LOG.stat().st_size > 512 * 1024:
        LOG.write_bytes(b'')
    return [child for child in children if child.poll() is None]
