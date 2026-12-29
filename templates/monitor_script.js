{% include 'announcement_script.js' %}

const monitorClock = createMonitorClock();
const endpoint = {{ url_for('state', slug=slug, monitor=True)|tojson }};
const byId = id => document.getElementById(id);
let state = null;
let received = 0;
let lastList = '';
let artworkUrl = null;

function showArtwork(url, fallback) {
  if (url === artworkUrl) return;
  artworkUrl = url;
  const container = byId('artwork');
  container.hidden = true;
  container.replaceChildren();
  byId('now').classList.remove('has-artwork');
  if (!url) return;

  const image = document.createElement('img');
  image.alt = '';
  image.referrerPolicy = 'no-referrer';
  image.addEventListener('load', () => {
    if (!container.contains(image)) return;
    if (image.naturalWidth <= 120 && fallback && fallback !== image.src) {
      image.src = fallback;
      fallback = null;
      return;
    }
    container.hidden = false;
    byId('now').classList.add('has-artwork');
  });
  image.addEventListener('error', () => {
    if (!container.contains(image)) return;
    if (fallback && fallback !== image.src) {
      image.src = fallback;
      fallback = null;
    } else {
      container.hidden = true;
      byId('now').classList.remove('has-artwork');
      image.remove();
    }
  });
  container.append(image);
  image.src = url;
}

function formatTime(value) {
  if (!Number.isFinite(value) || value < 0) return 'â€”';
  const seconds = Math.floor(value);
  return Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0');
}

function cell(className, text, label) {
  const node = document.createElement('span');
  node.className = className;
  node.textContent = text;
  if (label) {
    const unit = document.createElement('span');
    unit.className = 'unit';
    unit.textContent = label;
    node.append(unit);
  }
  return node;
}

function render() {
  const clockNow = monitorClock.now();
  document.body.classList.toggle('monitor-animation', !!state?.monitorAnimation);
  const background = state?.monitorBackground || (state?.monitorAnimation ? 'drift' : 'static');
  document.body.dataset.monitorBackground = ['static','drift','color'].includes(background) ? background : 'static';
  document.body.classList.toggle('monitor-hidden', document.hidden);
  const celebrating = !!celebration(state?.newYear, clockNow);
  document.body.classList.toggle('monitor-celebrating', celebrating);
  renderAnnouncement(state?.announcement, clockNow, celebrating, state);
  const timing = state?.waveformTiming || {};
  const duration = (value, low, high, fallback) => typeof value === 'number' && Number.isFinite(value) && value >= low && value <= high ? value : fallback;
  document.documentElement.style.setProperty('--ips-waveform-drift-duration', duration(timing.driftSeconds,10,300,75)+'s');
  document.documentElement.style.setProperty('--ips-waveform-color-duration', duration(timing.colorSeconds,4,120,24)+'s');
  const transitioning = !!state?.transitioning && Number.isFinite(state.transitionUntil) && clockNow < state.transitionUntil;
  const active = !!(state?.online && state.connected && (state.playing || transitioning));
  const awaitingTransition = !!(state?.online && state.connected && !state.playing && !transitioning && (state.transitionPending || state.transitioning));
  document.body.classList.toggle('monitor-waveform-paused', !active || state?.offline || ['paused','stopped'].includes(state.playbackState));
  if (!state || state.offline) return;
  if (state.layout) {
    for (const [key,value] of Object.entries(state.layout)) {
      document.documentElement.style.setProperty('--ips-'+key,value);
      for (const alpha of ['11','66','80','e6']) document.documentElement.style.setProperty('--ips-'+key+'_'+alpha,value+alpha);
    }
  }
  byId('visitor-vote').hidden = !state.monitorQr;
  const qrUrl = {{ url_for('visitor_qr', slug=slug)|tojson }} + '?scheme=' + location.protocol.slice(0,-1) + '&fg=' + encodeURIComponent(state.layout.qr_foreground) + '&bg=' + encodeURIComponent(state.layout.qr_background);
  if (state.monitorQr && byId('vote-qr').getAttribute('src') !== qrUrl) byId('vote-qr').src = qrUrl;
  showArtwork(active ? state.artwork : null, active ? state.artworkFallback : null);
  byId('player-label').textContent = !state.online ? {{ t('Liveshow')|tojson }} :
    !state.connected ? {{ t('Speler niet bereikbaar')|tojson }} : (transitioning || awaitingTransition) ? {{ t('Nummerovergang')|tojson }} : active ? {{ t('Nu aan het spelen')|tojson }} : '';
  byId('title').textContent = !state.online ? (state.liveText || {{ t('Liveshow actief')|tojson }}) :
    !state.connected ? {{ t('Even geen muziekstatus')|tojson }} : awaitingTransition ? {{ t('Muziekstatus bijwerken…')|tojson }} : active ? (state.title || {{ t('Nu aan het spelen')|tojson }}) : {{ t('Momenteel speelt er niks')|tojson }};
  byId('artist').textContent = active ? state.artist || '' : '';
  byId('artist').hidden = !active || !state.artist;
  byId('idle-status').hidden = !state.online || !state.connected || active || awaitingTransition;
  byId('idle-status').textContent = state.playbackState === 'paused' ? {{ t('Pauze')|tojson }} : {{ t('Player gestopt')|tojson }};
  byId('visitor-vote').hidden = !state.monitorQr || (state.online && state.connected && !active);
  const timed = active && state.title && state.duration > 0;
  byId('timing').hidden = !timed;
  if (timed) {
    const elapsed = state.playing ? (monitorClock.synchronized && Number.isFinite(state.serverTime) ? Math.max(0, clockNow-state.serverTime)/1000 : (performance.now()-received)/1000) : 0;
    const position = Math.min(state.duration, Math.max(0, state.position + elapsed));
    byId('remaining').textContent = formatTime(Math.ceil(state.duration - position));
    byId('progress').max = state.duration;
    byId('progress').value = position;
  }

  const hasQueue = state.queue.length > 0;
  const list = hasQueue ? state.queue : state.fallback;
  const pages = Math.max(1, Math.ceil(list.length / 4));
  const page = Math.floor(performance.now() / 12000) % pages;
  const start = page * 4;
  const shown = list.slice(start, start + 4);
  const key = JSON.stringify([hasQueue, list.length, start, shown]);
  if (key === lastList) return;
  lastList = key;
  byId('list-title').textContent = hasQueue ? {{ t('De wachtrij')|tojson }} : {{ t('Hierna uit de fallback')|tojson }};
  const count = hasQueue ? list.length + (list.length === 1 ? {{ t(' aanvraag')|tojson }} : {{ t(' aanvragen')|tojson }}) : {{ t('Geen aanvragen')|tojson }};
  byId('count').textContent = pages > 1 ? count + ' Â· ' + (page + 1) + '/' + pages : count;
  byId('empty').hidden = list.length > 0;
  byId('tracks').replaceChildren(...shown.map((track, index) => {
    const row = document.createElement('li');
    const song=cell('song','');song.append(cell('song-title',track.displayTitle || track.title));
    if(track.artist)song.append(cell('song-artist',track.artist));
    row.append(cell('rank', start + index + 1), song,
      cell('duration', formatTime(track.duration), {{ t('speelduur')|tojson }}));
    if (hasQueue) row.append(cell('score', track.votes, track.votes === 1 ? {{ t('stem')|tojson }} : {{ t('stemmen')|tojson }}));
    return row;
  }));
}

try {
  const cached = localStorage.getItem('ips-monitor-state');
  if (cached) {
    state = JSON.parse(cached);
    delete state.serverTime;
    received = performance.now();
    byId('screen').hidden = Boolean(state.offline);
    byId('message').hidden = !state.offline;
    render();
  }
} catch (_) {}

async function poll() {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 8000);
  try {
    const response = await fetch(endpoint, {cache: 'no-store', signal: controller.signal});
    if (!response.ok) throw new Error({{ t('Monitorstatus niet beschikbaar')|tojson }});
    state = await response.json();
    received = performance.now();
    try { localStorage.setItem('ips-monitor-state', JSON.stringify(state)); } catch (_) {}
    byId('screen').hidden = Boolean(state.offline);
    byId('message').hidden = !state.offline;
    if (state.offline) {
      if (typeof state.offlineHtml === 'string') byId('message').innerHTML = '<div class="offline-content">'+state.offlineHtml+'</div>';
      else byId('message').textContent = state.offlineText;
    }
    render();
  } catch (error) {
    if (!state) {
      byId('screen').hidden = true;
      byId('message').hidden = false;
      byId('message').textContent = {{ t('Verbinding met de jukebox onderbroken')|tojson }};
    }
  } finally {
    clearTimeout(timeout);
    setTimeout(poll, 3000);
  }
}

async function syncClock(samples=1) {
  for(let i=0;i<samples;i++) {
    const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),2500);
    try {
      const sent=performance.now();
      const response=await fetch({{ url_for('monitor_time')|tojson }},{cache:'no-store',signal:controller.signal});
      if(response.ok){const data=await response.json();monitorClock.sample(data.serverTime,sent,performance.now())}
    } catch(_) {} finally {clearTimeout(timeout)}
  }
}
function renderOnSecond(){render();setTimeout(renderOnSecond,Math.max(15,1000-(monitorClock.now()%1000)+15))}
syncClock(3);
setInterval(()=>syncClock(),30000);
document.addEventListener('visibilitychange',()=>{document.body.classList.toggle('monitor-hidden',document.hidden);if(!document.hidden){syncClock(3);render()}});
renderOnSecond();
poll();
