import { upperBound, number } from './scene.js';

const palette = { x: '#069b98', y: '#f38441', z: '#9364e4' };
const labels = { velocity: 'mm/s', acceleration: 'mm/s²', jerk: 'mm/s³' };
const margins = { t: 9, l: 58, b: 34, r: 30 };
const svgNS = 'http://www.w3.org/2000/svg';

export class MetricGraph {
  constructor(onSeek) {
    this.element = document.querySelector('#plot');
    this.cursor = document.querySelector('#cursor');
    this.tooltip = document.querySelector('#graph-values');
    this.metric = 'velocity';
    this.time = 0;
    this.duration = 0;
    this.element.addEventListener('pointermove', event => {
      this.hoverX = event.clientX - this.element.getBoundingClientRect().left;
      this.showValues();
    });
    this.element.addEventListener('pointerleave', () => {
      this.hoverX = undefined;
      this.tooltip.hidden = true;
    });
    this.element.addEventListener('click', event => {
      const offset = event.clientX - this.element.getBoundingClientRect().left;
      const ratio = (offset - margins.l) / this.graphWidth;
      if (ratio >= 0 && ratio <= 1 && this.duration) onSeek(ratio * this.duration);
    });
    this.observer = new ResizeObserver(() => this.redraw());
    this.observer.observe(this.element);
  }

  get graphWidth() {
    return this.element.clientWidth - margins.l - margins.r;
  }

  setData(data, metric) {
    this.metric = metric;
    this.data = data;
    this.duration = data?.duration || 0;
    document.querySelector('#unit-label').textContent = labels[metric];
    const legend = document.querySelector('#legend');
    legend.replaceChildren();
    this.traces = [];
    this.observations = [];
    this.tooltip.hidden = true;
    if (data) {
      for (const axis of data.axes) {
        const entry = document.createElement('span');
        entry.textContent = axis.toUpperCase();
        entry.style.setProperty('--line', palette[axis]);
        legend.append(entry);
        const x = [], y = [];
        data[metric][axis].forEach((v, i) => {
          if (v !== null) {
            x.push(data.time[i]);
            y.push(v);
          }
        });
        if (x.length) {
          this.observations.push({ x, y, axis });
          this.traces.push(series(x, y, axis));
        }
      }
    }
    this.redraw();
  }

  showValues() {
    const ratio = (this.hoverX - margins.l) / this.graphWidth;
    const t = ratio * this.duration;
    this.tooltip.hidden = true;
    if (!(ratio >= 0 && ratio <= 1) || t > this.time) return;
    const lines = [];
    for (const {x, y, axis} of this.observations) {
      const i = upperBound(x, t) - 1;
      if (i < 0) continue;
      lines.push(axis.toUpperCase() + '   ' + number(y[i]) + ' ' + labels[this.metric] +
        '   ·   ' + number(x[i], 6) + ' s');
    }
    if (!lines.length) return;
    this.tooltip.textContent = lines.join('\n');
    this.tooltip.hidden = false;
    this.tooltip.style.left = Math.max(0, Math.min(this.hoverX + 12,
      this.element.clientWidth - this.tooltip.offsetWidth)) + 'px';
  }

  redraw() {
    if (!this.element.clientWidth || !this.element.clientHeight) return;
    const empty = !this.traces?.length;
    document.querySelector('#graph-empty').hidden = !empty || !this.data;
    this.cursor.hidden = empty;
    if (empty) {
      if (this.element.data) Plotly.purge(this.element);
      return;
    }
    const axis = {
      gridcolor: '#e6ebf2', zerolinecolor: '#bdc7d6', fixedrange: true,
      tickfont: { color: '#73829b', size: 11 },
    };
    Plotly.react(this.element, this.traces, {
      width: this.element.clientWidth,
      height: this.element.clientHeight,
      margin: margins, showlegend: false, hovermode: false, separators: ',.',
      font: { family: 'Inter, sans-serif' },
      xaxis: { ...axis, range: [0, this.duration || 1], ticksuffix: ' s', nticks: this.graphWidth < 500 ? 5 : 10 },
      yaxis: { ...axis, nticks: 6, rangemode: 'tozero', tickformat: '~s' },
    }, { displayModeBar: false, staticPlot: true }).then(() => {
      this.prepareClips();
      this.reveal(this.time);
    });
  }

  prepareClips() {
    // Use plot coordinates. CSS inset() uses the trace's bounding box,
    // which is too short if the recording begins or ends at rest.
    const defs = this.element.querySelector('svg.main-svg defs');
    if (!defs) return;
    for (const clip of defs.querySelectorAll('.history')) clip.remove();
    this.element.querySelectorAll('.scatterlayer .trace').forEach((layer, i) => {
      const series = this.observations[i];
      if (!series) return;
      const clip = document.createElementNS(svgNS, 'clipPath');
      clip.id = 'history-' + series.axis;
      clip.setAttribute('class', 'history');
      clip.setAttribute('clipPathUnits', 'userSpaceOnUse');
      const rect = document.createElementNS(svgNS, 'rect');
      rect.setAttribute('x', -3);
      rect.setAttribute('y', -8);
      rect.setAttribute('height', this.element.clientHeight + 16);
      clip.append(rect);
      defs.append(clip);
      layer.setAttribute('clip-path', 'url(#' + clip.id + ')');
      series.rect = rect;
    });
  }

  reveal(time) {
    this.time = time;
    if (!this.traces?.length || !this.element.clientWidth) return;
    const x = this.duration ? this.graphWidth * time / this.duration : 0;
    this.cursor.style.left = (margins.l + x) + 'px';
    // No slope leading to a future point, even on sparse asynchronous axes.
    const width = this.graphWidth;
    for (const {x: timestamps, rect} of this.observations) {
      if (!rect) continue;
      const index = upperBound(timestamps, time) - 1;
      const reached = index < 0 ? 0 : width * timestamps[index] / (this.duration || 1);
      const padding = index === timestamps.length - 1 ? 6 : 3;
      rect.setAttribute('width', index < 0 ? 0 : reached + padding);
    }
    if (this.hoverX !== undefined) this.showValues();
  }
}

function series(times, values, axis) {
  const x = [], y = [];
  // Only break a gap much longer than its neighbors. A slower portion
  // of the same motion still contains genuine observations.
  const deltas = times.slice(1).map((t, i) => t - times[i]);
  for (let i = 0; i < times.length; i++) {
    const local = Math.max(deltas[i - 2] || 0, deltas[i] || 0);
    if (i && local && deltas[i - 1] > 8 * local) {
      x.push(null);
      y.push(null);
    }
    x.push(times[i]);
    y.push(values[i]);
  }
  return {
    x, y, type: 'scatter', mode: x.length < 70 ? 'lines+markers' : 'lines',
    line: { width: 2, color: palette[axis] },
    marker: { size: 4, color: palette[axis] },
    connectgaps: false, name: axis.toUpperCase(),
  };
}
