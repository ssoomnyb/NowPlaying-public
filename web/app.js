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
  // 오류일 때는 아티스트 줄에 오류 문구(예: "PC에서 재인증 필요")를 보인다
  document.getElementById('artist').textContent =
    np.state === 'error' ? (np.error || '') : (np.artist || '');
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

// progress_ms는 허브가 조회한 시점(fetched_at, 초)의 값이다.
// 받은 시점(receivedAt)부터 더하면, 같은 조회 결과를 다시 받을 때마다 뒤로 튀고
// 조회 후 받기까지 걸린 시간(최대 조회 주기)만큼 늦게 보인다.
// 그래서 fetched_at부터 흐른 시간을 더한다. PC와 브라우저 시계가 크게 다르면
// (음수이거나 MAX_AGE_MS 초과) 예전처럼 receivedAt 기준으로 돌아간다.
const MAX_AGE_MS = 60000;

function elapsedSinceFetch() {
  const now = Date.now();
  if (np.fetched_at) {
    const age = now - np.fetched_at * 1000;
    if (age >= 0 && age <= MAX_AGE_MS) return age;
  }
  return now - receivedAt;
}

function animateProgress() {
  let prog = (np.progress_ms || 0) + elapsedSinceFetch();
  if (np.duration_ms > 0) prog = Math.min(prog, np.duration_ms);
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
