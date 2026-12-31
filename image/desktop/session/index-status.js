// Both explorers read the same local electrs tip. Keep the UI usable during initial sync.
(() => {
  const notice = document.createElement('aside');
  notice.setAttribute('role', 'status');
  notice.style.cssText = 'position:sticky;top:0;z-index:10000;padding:8px 16px;background:#293a49;color:white;font:14px/1.4 sans-serif';
  const waiting = 'Waiting for the local mainnet index. On a new node, indexing starts after Bitcoin Core finishes its initial sync. Open Node status to see progress.';
  notice.textContent = waiting;
  notice.hidden = true;
  document.body.prepend(notice);
  async function refresh() {
    try {
      const get = path => fetch(path, {cache: 'no-store', signal: AbortSignal.timeout(5000)});
      const hash = (await (await get('/api/blocks/tip/hash')).text()).trim();
      if (!/^[0-9a-f]{64}$/.test(hash)) throw new Error('no index');
      const tip = await (await get('/api/block/' + hash)).json();
      const hours = Math.floor((Date.now() / 1000 - tip.timestamp) / 3600);
      if (!Number.isFinite(hours)) throw new Error('no time');
      // The same limit as image/app/tips.py.
      notice.hidden = hours < 4;
      notice.textContent = 'These pages end at block ' + tip.height + ', ' + hours + ' hours ago. Later payments are missing here, so a balance can be wrong.';
    } catch {
      notice.textContent = waiting;
      notice.hidden = false;
    }
  }
  refresh();
  window.setInterval(refresh, 15000);
})();
