const POLL_MS = 5000;

let np = null;
let receivedAt = 0;
let rafId = null;

async function poll() {
  try {
    const res = await fetch('/api/now-playing', { cache: 'no-store' });
    if (res.ok) {
      np = await res.json();
      receivedAt = Date.now();
      render();
    }
  } catch (_) {}
  setTimeout(poll, POLL_MS);
}

function fmt(ms) {
  const s = Math.floor((ms || 0) / 1000);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

function render() {
  if (!np) return;

  document.getElementById('title').textContent = np.title || '—';
  document.getElementById('artist').textContent = np.artist || '';
  document.getElementById('album').textContent = np.album || '';

  const art = document.getElementById('art');
  const placeholder = document.getElementById('art-placeholder');
  if (np.art_url) {
    art.src = np.art_url;
    art.style.display = 'block';
    placeholder.style.display = 'none';
  } else {
    art.style.display = 'none';
    placeholder.style.display = '';
  }

  const labels = { playing: '재생 중', paused: '일시정지', idle: '정지됨', error: '오류' };
  document.getElementById('status').textContent = labels[np.state] || np.state || '';

  if (rafId) cancelAnimationFrame(rafId);
  if (np.state === 'playing') {
    animateProgress();
  } else {
    setProgress(np.progress_ms, np.duration_ms);
  }
}

function animateProgress() {
  const drift = Date.now() - receivedAt;
  const prog = (np.progress_ms || 0) + drift;
  setProgress(prog, np.duration_ms);
  rafId = requestAnimationFrame(animateProgress);
}

function setProgress(prog, dur) {
  const pct = dur > 0 ? Math.min(prog / dur * 100, 100) : 0;
  document.getElementById('progress-bar').style.width = pct + '%';
  document.getElementById('time').textContent =
    dur > 0 ? `${fmt(prog)} / ${fmt(dur)}` : '';
}

poll();
