import { drawIcons } from './vendor/ui.js';
import { MotionScene, number } from './scene.js';
import { MetricGraph } from './graph.js';

const el = id => document.getElementById(id);
const all = selector => Array.from(document.querySelectorAll(selector));
const axisNames = ['x', 'y', 'z'];
const dimensions = ['X doğrusu', 'XY düzlemi', 'XYZ uzayı'];
const state = {
  axes: ['x', 'y'], raw: null, result: null, data: null,
  metric: 'velocity', time: 0, playing: false, busy: false,
};
const scene = new MotionScene(el('scene'));
const chart = new MetricGraph(seek);
const modal = el('modal');
const nt = new Intl.NumberFormat('tr-TR');
const formatTime = (t, duration = t) => {
  if (duration > 0 && duration < 1e-7) return number(t * 1e9) + ' ns';
  if (duration > 0 && duration < .0001) return number(t * 1e6) + ' µs';
  if (duration > 0 && duration < .1) return number(t * 1e3) + ' ms';
  return number(t) + ' s';
};

function icon(name) {
  return '<i data-lucide="' + name + '"></i>';
}

function setButton(id, label, name) {
  const button = el(id);
  button.title = label;
  button.setAttribute('aria-label', label);
  button.innerHTML = icon(name);
  drawIcons();
}

function message(text, isError = false) {
  el('notice').textContent = text;
  el('notice').classList.toggle('error', isError);
  el('notice').hidden = !text;
  if (isError) el('notice').scrollIntoView({block: 'nearest'});
}

function show(title, content) {
  el('modal-title').textContent = title;
  const box = el('modal-content');
  box.replaceChildren();
  if (typeof content === 'string') box.innerHTML = content;
  else box.append(content);
  if (!modal.open) modal.showModal();
}

function table(columns, rows) {
  const wrap = document.createElement('div');
  wrap.className = 'table-wrap';
  const grid = document.createElement('table');
  for (const [index, row] of [columns, ...rows].entries()) {
    const tr = grid.insertRow();
    for (const value of row) {
      const cell = document.createElement(index ? 'td' : 'th');
      cell.textContent = value;
      tr.append(cell);
    }
  }
  wrap.append(grid);
  return wrap;
}

async function request(path, method = 'GET', data) {
  const options = { method };
  if (data instanceof FormData) options.body = data;
  else if (data) {
    options.headers = { 'Content-Type': 'application/json' };
    options.body = JSON.stringify(data);
  }
  const response = await fetch('/api/' + path, options);
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(typeof error.detail === 'string' ? error.detail : 'İşlem tamamlanamadı. Dosyayı ve ayarları kontrol edin.');
  }
  return response.json();
}

async function busy(label, action) {
  if (state.busy) return;
  state.busy = true;
  message('');
  el('busy-label').textContent = label;
  el('busy').hidden = false;
  document.querySelector('aside').inert = true;
  el('examples').disabled = true;
  try {
    await action();
  } catch (error) {
    message(error.message, true);
  } finally {
    state.busy = false;
    el('busy').hidden = true;
    document.querySelector('aside').inert = false;
    el('examples').disabled = false;
  }
}

function columnSelect(field, columns, value) {
  field.replaceChildren(new Option('Seçin', ''));
  for (const column of columns) field.add(new Option(column, column));
  field.value = columns.includes(value) ? value : '';
}

function axisForm(config) {
  const basic = el('channels'), advanced = el('detail-fields');
  basic.innerHTML = '<span></span><span>STEP</span><span>DIR</span><span>Darbe/mm</span>';
  advanced.innerHTML = '<span></span><span>STEP kenarı</span><span>İleri DIR</span><span>İlk mm</span>';
  const columns = state.raw?.columns || [];
  for (const a of state.axes) {
    const axis = a.toUpperCase();
    const tag = '<span class="axis ' + a + '">' + axis + '</span>';
    basic.insertAdjacentHTML('beforeend', tag +
      '<select id="step-' + a + '" aria-label="' + axis + ' STEP" required></select>' +
      '<select id="dir-' + a + '" aria-label="' + axis + ' DIR" required></select>' +
      '<input id="scale-' + a + '" type="number" min="0" step="any" placeholder="Girin" aria-label="' + axis + ' darbe/mm" required>');
    advanced.insertAdjacentHTML('beforeend', tag +
      '<select id="edge-' + a + '" aria-label="' + axis + ' etkin kenar"><option value="rising">Yükselen</option><option value="falling">Düşen</option></select>' +
      '<select id="positive-' + a + '" aria-label="' + axis + ' pozitif DIR"><option value="1">1</option><option value="0">0</option></select>' +
      '<input id="initial-' + a + '" type="number" step="any" aria-label="' + axis + ' başlangıç konumu (mm)" required>');
    const settings = config?.channels?.[a] ?? state.raw?.inferred.channels[a];
    for (const field of ['step', 'dir']) columnSelect(el(field + '-' + a), columns, settings?.[field]);
    el('scale-' + a).value = settings?.scale ?? '';
    el('initial-' + a).value = settings?.initial ?? 0;
    el('positive-' + a).value = settings?.positive ?? 1;
    el('edge-' + a).value = settings?.edge ?? 'rising';
  }
}

function rawConfig() {
  const channels = {};
  for (const a of state.axes) {
    channels[a] = {
      step: el('step-' + a).value, dir: el('dir-' + a).value,
      scale: el('scale-' + a).valueAsNumber, initial: el('initial-' + a).valueAsNumber,
      positive: Number(el('positive-' + a).value), edge: el('edge-' + a).value,
    };
  }
  return {
    axes: state.axes, channels, mode: 'raw', time: el('time').value,
    unit: el('unit').value, sample_rate: el('rate').valueAsNumber,
  };
}

function configureAxes(count, config) {
  state.axes = axisNames.slice(0, count);
  for (const button of all('[data-count]')) button.setAttribute('aria-pressed', Number(button.dataset.count) === count);
  el('stage-title').textContent = dimensions[count - 1];
  axisForm(config);
}

function unitChanged() {
  const samples = el('unit').value === 'sample';
  el('frequency').hidden = !samples;
  el('rate').required = samples;
}

function invalidate() {
  if (state.result || state.data) {
    setResult(null);
    message('');
  }
}

function setSource(info, exampleName) {
  const settings = info.config || info.inferred;
  state.raw = info;
  el('raw-name').textContent = info.name;
  el('raw-meta').textContent = (exampleName ? (exampleName === 'sigrok_xy' ? 'Gerçek ölçüm' : 'Sentetik örnek') + ' · ' : '') +
    info.columns.length + ' sütun';
  el('calculate').disabled = false;
  el('preview').disabled = false;
  columnSelect(el('time'), info.columns, settings.time);
  el('unit').value = settings.unit || '';
  el('rate').value = settings.sample_rate ?? '';
  unitChanged();
  const inferredCount = axisNames.filter(a => settings.channels[a]?.step && settings.channels[a]?.dir).length;
  configureAxes(settings.axes?.length || inferredCount || state.axes.length, settings);
  setResult(null);
}

function setResult(result, filename) {
  state.result = result;
  el('output-name').textContent = result ? filename : 'Sonuç bekleniyor';
  el('output-meta').textContent = result ? nt.format(result.row_count) + ' satır · ' + formatTime(result.duration) : '';
  el('output-chip').classList.toggle('ready', !!result);
  for (const id of ['statistics', 'csv', 'send']) el(id).disabled = !result;
  message(result?.warnings.join(' ') || '');
  loadScene(null);
}

async function calculate() {
  const result = await request('analyze/' + state.raw.id, 'POST', rawConfig());
  const name = state.raw.name.replace(/\.[^.]*$/, '') + '_motion.csv';
  setResult(result, name);
}

function useExample(key, startup = false) {
  return busy('Örnek kayıt işleniyor…', async () => {
    const info = await request('examples/' + key, 'POST');
    setSource(info, key);
    await calculate();
    loadScene(state.result, startup ? 6.85 : 0);
  });
}

function fileSelected(mode, file) {
  if (!file) return;
  busy('Dosya okunuyor…', async () => {
    const body = new FormData();
    body.append('file', file);
    const info = await request('uploads', 'POST', body);
    if (mode === 'raw') {
      setSource(info);
      return;
    }
    const count = axisNames.filter(a => info.columns.includes(a + '_position_mm')).length;
    if (!count || !info.columns.includes('time_s')) {
      throw new Error('Konum dosyasında time_s, x_position_mm ve x_velocity_mm_s sütunları gerekli.');
    }
    const result = await request('analyze/' + info.id, 'POST', {
      mode: 'motion', axes: axisNames.slice(0, count), time: 'time_s', unit: 's',
    });
    configureAxes(count, rawConfig());
    setResult(result, info.name);
  });
}

function loadScene(data, time = 0) {
  pause();
  state.data = data;
  el('empty').hidden = !!data;
  el('readings').replaceChildren();
  for (const a of data?.axes || []) {
    el('readings').insertAdjacentHTML('beforeend', '<span><b class="' + a + '">' + a.toUpperCase() +
      '</b><output id="position-' + a + '"></output> <small>mm</small></span>');
  }
  for (const id of ['play', 'reset', 'seek', 'speed']) el(id).disabled = !data?.duration;
  for (const id of ['settings', 'zoom-in', 'zoom-out', 'fit']) el(id).disabled = !data;
  el('render').disabled = !data && !videoJob;
  el('end').textContent = formatTime(data?.duration || 0);
  scene.trail = (data?.duration || 1) * .8125;
  scene.load(data);
  chart.setData(data, state.metric);
  showTime(time);
}

function showTime(time) {
  const data = state.data;
  const t = Math.max(0, Math.min(time, data?.duration || 0));
  state.time = t;
  el('elapsed').textContent = formatTime(t, data?.duration);
  el('seek').value = data?.duration ? t / data.duration : 0;
  el('seek').style.setProperty('--progress', (el('seek').value * 100) + '%');
  if (!data) return;
  const i = scene.draw(t);
  for (const a of data.axes) el('position-' + a).textContent = number(data.position[a][i], 3);
  chart.reveal(t);
}

function seek(t) {
  showTime(t);
  state.baseTime = state.time;
  state.started = performance.now();
}

function pause() {
  if (!state.playing) return;
  state.playing = false;
  cancelAnimationFrame(state.frame);
  setButton('play', 'Oynat', 'play');
}

function animate() {
  if (!state.playing) return;
  const t = state.baseTime + (performance.now() - state.started) / 1000 * Number(el('speed').value);
  showTime(t);
  if (t >= state.data.duration) pause();
  else state.frame = requestAnimationFrame(animate);
}

function togglePlay() {
  if (state.playing) return pause();
  if (!state.data?.duration) return;
  seek(state.time >= state.data.duration ? 0 : state.time);
  state.playing = true;
  setButton('play', 'Duraklat', 'pause');
  animate();
}

function download(url, name) {
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
}

function preview() {
  const { columns, rows, name, id } = state.raw;
  show(name, table(columns, rows));
  const save = document.createElement('button');
  save.textContent = 'Ham CSV indir';
  save.onclick = () => download('/api/sources/' + id, name);
  el('modal-content').append(save);
}

function statistics() {
  const data = state.result;
  const rows = data.axes.map(a => {
    const { positive, negative, net } = data.summary[a];
    return [a.toUpperCase(), nt.format(positive), nt.format(negative), nt.format(net), number(data.position[a].at(-1))];
  });
  const kind = data.summary_kind === 'pulses' ? 'Darbe sayıları' : 'Konum değişimleri';
  show(kind, table(['Eksen', 'İleri', 'Geri', 'Net', 'Son konum (mm)'], rows));
  const p = document.createElement('p');
  p.className = 'hint';
  p.textContent = 'Komut konumu ve türevleri, kaydedilen sinyallerden elde edilen ideal hareketi gösterir.';
  el('modal-content').append(p);
}

function changeMetric(button) {
  for (const tab of all('[data-metric]')) tab.setAttribute('aria-pressed', tab === button);
  state.metric = button.dataset.metric;
  document.querySelector('.visuals').classList.remove('folded');
  setButton('collapse', 'Grafiği gizle', 'chevron-down');
  chart.setData(state.data, state.metric);
  chart.reveal(state.time);
}

function settings() {
  show('Hareket izi', '<form id="trail-form"><label>İzin görünme süresi (kayıt saniyesi)' +
    '<input type="number" id="trail" min="0" step="any" required></label>' +
    '<p class="hint">İz kayıt zamanına göre söner. Bu süre hem önizlemede hem videoda geçerlidir.</p>' +
    '<button class="primary">Uygula</button></form>');
  el('trail').value = Number(scene.trail.toPrecision(7));
  el('trail-form').onsubmit = event => {
    event.preventDefault();
    if (!(el('trail').valueAsNumber > 0)) return el('trail').focus();
    scene.trail = el('trail').valueAsNumber;
    scene.draw(state.time);
    modal.close();
  };
}

let videoJob = null;
function videoProgress() {
  show('Video oluşturuluyor', '<p id="status"></p><progress id="percent" max="1"></progress>' +
    '<p class="hint">Bu pencereyi kapatıp analiz yapmaya devam edebilirsiniz. Videonuz üst menüde hazır olacak.</p>' +
    '<button id="cancel-video">İptal et</button>');
  el('cancel-video').onclick = async () => {
    const job = videoJob;
    if (!job) return;
    try {
      await request('video/' + job.id, 'DELETE');
      if (job === videoJob) finishVideo();
      modal.close();
    } catch (error) { el('status').textContent = error.message; }
  };
  updateProgress();
}

function finishVideo() {
  videoJob = null;
  el('render').disabled = !state.data;
  el('render').querySelector('span').textContent = 'Video oluştur';
}

function videoReady() {
  const job = videoJob;
  show('Video hazır', '<p>MP4 dosyanız hazır. İndirmeyi tarayıcınız yönetecek.</p>' +
    '<button class="primary" id="video-download">MP4 indir</button> <button id="new-video">Yeni video</button>');
  el('video-download').onclick = () => {
    download('/api/video/' + job.id + '/file', 'hareket.mp4');
    finishVideo();
    modal.close();
  };
  el('new-video').onclick = () => {
    finishVideo();
    modal.close();
    if (state.data) videoOptions();
  };
}

function updateProgress() {
  const percent = Math.round(100 * (videoJob.progress || 0));
  const label = videoJob.ready ? 'MP4 hazır' : 'Video %' + percent;
  el('render').querySelector('span').textContent = label;
  if (!modal.open || !el('status')) return;
  if (videoJob.ready) return videoReady();
  el('percent').value = videoJob.progress || 0;
  el('status').textContent = percent ? 'Kareler işleniyor · %' + percent : 'Manim başlatılıyor…';
}

async function monitorVideo(job) {
  try {
    while (videoJob === job) {
      const status = await request('video/' + job.id);
      if (videoJob !== job) return;
      if (status.state === 'error') throw new Error(status.error);
      if (status.state === 'cancelled') return finishVideo();
      job.progress = status.progress;
      job.ready = status.state === 'ready';
      updateProgress();
      if (job.ready) return;
      await new Promise(resolve => setTimeout(resolve, 500));
    }
  } catch (error) {
    if (job !== videoJob) return;
    if (modal.open && el('status')) modal.close();
    finishVideo();
    message(error.message, true);
  }
}

function videoOptions() {
  if (videoJob) return videoJob.ready ? videoReady() : videoProgress();
  const speed = Number(el('speed').value);
  const metric = document.querySelector('.visuals').classList.contains('folded') ? 'none' : state.metric;
  show('Video oluştur', '<p>Manim tüm kaydı seçtiğiniz hızda işleyecek.</p>' +
    '<label>MP4 kalitesi<select id="quality"><option value="1080p">Full HD · 1920 × 1080 · 60 FPS</option>' +
    '<option value="720p">HD · 1280 × 720 · 30 FPS</option></select></label>' +
    '<p class="hint">Oynatma hızı ' + speed + '× · Yaklaşık süre ' + formatTime(state.data.duration / speed) +
    '</p><button class="primary" id="start-video">Oluşturmayı başlat</button>');
  el('start-video').onclick = async () => {
    el('start-video').disabled = true;
    el('render').disabled = true;
    try {
      videoJob = await request('analysis/' + state.data.id + '/render', 'POST', {
        speed, trail: scene.trail, metric, quality: el('quality').value,
      });
      if (modal.open && el('start-video')) videoProgress();
      monitorVideo(videoJob);
    } catch (error) {
      modal.close();
      message(error.message, true);
    } finally { el('render').disabled = false; }
  };
}

el('guide').onclick = () => show('Kullanım kılavuzu', el('help').content.cloneNode(true));
el('close').onclick = () => modal.close();
el('preview').onclick = preview;
el('statistics').onclick = statistics;
el('examples').onclick = () => {
  el('sample-menu').hidden = !el('sample-menu').hidden;
  el('examples').setAttribute('aria-expanded', !el('sample-menu').hidden);
};
function closeMenu() {
  el('sample-menu').hidden = true;
  el('examples').setAttribute('aria-expanded', 'false');
}
document.addEventListener('click', event => {
  if (!el('examples').contains(event.target)) closeMenu();
});
for (const button of all('[data-sample]')) button.onclick = () => useExample(button.dataset.sample);
for (const button of all('[data-count]')) {
  button.onclick = () => {
    const count = Number(button.dataset.count);
    if (count === state.axes.length) return;
    configureAxes(count, rawConfig());
    invalidate();
  };
}
for (const mode of ['raw', 'motion']) {
  const file = el(mode + '-file');
  el(mode + '-open').onclick = () => file.click();
  file.onchange = () => {
    fileSelected(mode, file.files[0]);
    file.value = '';
  };
}
el('unit').onchange = unitChanged;
el('config').addEventListener('input', invalidate);
el('config').addEventListener('invalid', event => {
  if (el('advanced').contains(event.target)) el('advanced').open = true;
}, true);
el('config').onsubmit = event => {
  event.preventDefault();
  busy('Konum ve türevleri hesaplanıyor…', calculate);
};
el('send').onclick = () => {
  loadScene(state.result);
  if (window.innerWidth <= 960) document.querySelector('.stage').scrollIntoView({block: 'center'});
};
el('csv').onclick = () => download('/api/analysis/' + state.result.id + '/csv', el('output-name').textContent);
el('seek').oninput = () => seek(el('seek').valueAsNumber * state.data.duration);
el('play').onclick = togglePlay;
el('reset').onclick = () => { pause(); seek(0); };
el('speed').onchange = () => seek(state.time);
el('zoom-in').onclick = () => scene.magnify(1.3);
el('zoom-out').onclick = () => scene.magnify(1 / 1.3);
el('fit').onclick = () => scene.fit();
el('settings').onclick = settings;
el('maximize').onclick = () => {
  const big = document.querySelector('.visuals').classList.toggle('expanded');
  setButton('maximize', big ? 'Küçült' : 'Görünümü büyüt', big ? 'minimize' : 'maximize');
};
el('collapse').onclick = () => {
  const folded = document.querySelector('.visuals').classList.toggle('folded');
  setButton('collapse', folded ? 'Grafiği aç' : 'Grafiği gizle', 'chevron-down');
};
for (const button of all('[data-metric]')) button.onclick = () => changeMetric(button);
el('render').setAttribute('aria-label', 'Video oluştur');
el('render').onclick = videoOptions;
document.addEventListener('keydown', event => {
  if (modal.open) return;
  if (event.key === 'Escape') {
    closeMenu();
    if (document.querySelector('.expanded')) el('maximize').click();
  }
  if (event.code === 'Space' && !event.target.closest('input,button,select,summary')) {
    event.preventDefault();
    togglePlay();
  }
});

drawIcons();
configureAxes(2);
el('preview').disabled = true;
el('calculate').disabled = true;
setResult(null);
useExample('infinity', true);
