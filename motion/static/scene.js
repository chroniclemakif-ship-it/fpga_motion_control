import { Vector3, Matrix4 } from './vendor/ui.js';

export function upperBound(series, value) {
  let left = 0, right = series.length;
  while (left < right) {
    const middle = Math.floor((left + right) / 2);
    if (series[middle] <= value) left = middle + 1;
    else right = middle;
  }
  return left;
}

export function number(value, digits = 3) {
  if (value !== 0 && Math.abs(value) < 0.5 * 10 ** (-digits)) {
    return value.toExponential(2).replace('.', ',');
  }
  return value.toFixed(digits).replace('.', ',');
}

const iso = new Matrix4().set(
  Math.sqrt(3) / 2, -Math.sqrt(3) / 2, 0, 0,
  -.5, -.5, 1, 0,
  0, 0, 1, 0,
  0, 0, 0, 1,
);
function stepSize(target) {
  const power = 10 ** Math.floor(Math.log10(target));
  return [1, 2, 5, 10].find(n => n * power >= target) * power;
}
const tickText = value => Number(value.toPrecision(5)).toString().replace('.', ',');
const clamp = (v, low, high) => Math.min(high, Math.max(low, v));

export class MotionScene {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.zoom = 1;
    this.pan = [0, 0];
    this.time = 0;
    this.trail = 1;
    this.observer = new ResizeObserver(() => this.resize());
    this.observer.observe(canvas);
    canvas.addEventListener('pointerdown', event => {
      this.drag = [event.clientX - this.pan[0], event.clientY - this.pan[1]];
      canvas.setPointerCapture(event.pointerId);
    });
    canvas.addEventListener('pointermove', event => {
      if (!canvas.hasPointerCapture(event.pointerId) || !this.drag) return;
      this.pan = [event.clientX - this.drag[0], event.clientY - this.drag[1]];
      this.draw(this.time);
    });
    canvas.addEventListener('lostpointercapture', () => { this.drag = null; });
  }

  load(data) {
    this.data = data;
    this.time = 0;
    if (!data) {
      this.ctx.clearRect(0, 0, this.width, this.height);
      return;
    }
    const { x, y, z } = data.position;
    const low = new Vector3(Infinity, Infinity, Infinity);
    const high = new Vector3(-Infinity, -Infinity, -Infinity);
    this.xyz = data.axes.length === 3;
    this.points = x.map((value, i) => {
      const p = new Vector3(value, y?.[i] ?? 0, z?.[i] ?? 0);
      low.min(p);
      high.max(p);
      return this.xyz ? p.applyMatrix4(iso) : p;
    });
    this.low = low;
    this.high = high;
    this.center = low.clone().lerp(high, .5);
    if (this.xyz) this.center.applyMatrix4(iso);
    this.span = high.clone().sub(low);
    if (this.xyz) {
      const {x, y, z} = this.span;
      this.span.set((x + y) * Math.sqrt(3) / 2, z + (x + y) / 2, 0);
    }
    this.fit();
  }

  resize() {
    const { clientWidth, clientHeight } = this.canvas;
    const ratio = window.devicePixelRatio || 1;
    this.width = clientWidth;
    this.height = clientHeight;
    this.canvas.width = Math.round(clientWidth * ratio);
    this.canvas.height = Math.round(clientHeight * ratio);
    this.ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    this.draw(this.time);
  }

  fit() {
    this.zoom = 1;
    this.pan = [0, 0];
    this.resize();
  }

  magnify(factor) {
    this.zoom = clamp(this.zoom * factor, .25, 32);
    this.draw(this.time);
  }

  draw(t) {
    this.time = t;
    const { ctx, data, width, height, center, span } = this;
    if (!data || !width || !height) return;
    ctx.clearRect(0, 0, width, height);
    const scale = span.x || span.y
      ? Math.min(span.x ? width * .82 / span.x : Infinity, span.y ? height * .79 / span.y : Infinity)
      : Math.min(width, height) / 2;
    this.scale = scale * this.zoom;
    this.ox = width / 2 - center.x * this.scale + this.pan[0];
    this.oy = height / 2 + center.y * this.scale + this.pan[1];
    ctx.font = '11px Inter, sans-serif';
    ctx.textBaseline = 'middle';
    ctx.lineWidth = 1;
    if (this.xyz) this.floorGrid();
    else this.grid();
    const index = Math.max(0, upperBound(data.time, t) - 1);
    const point = this.toPixel(this.points[index]);
    if (data.axes.length === 2) {
      ctx.setLineDash([4, 5]);
      this.line([this.ox, point[1]], point, '#60cbbb66');
      this.line([point[0], this.oy], point, '#60cbbb66');
      ctx.setLineDash([]);
    }
    this.drawTrail(index);
    this.marker(...point);
    return index;
  }

  toPixel(p) {
    return [this.ox + p.x * this.scale, this.oy - p.y * this.scale];
  }

  line(a, b, color) {
    const ctx = this.ctx;
    ctx.beginPath();
    ctx.moveTo(...a);
    ctx.lineTo(...b);
    ctx.strokeStyle = color;
    ctx.stroke();
  }

  grid() {
    const { ctx, width, height, scale, ox, oy } = this;
    const two = this.data.axes.length === 2;
    const interval = stepSize((width > 500 ? 64 : 45) / scale);
    const dx = interval * scale;
    const ay = clamp(oy, 22, height - 28);
    const ax = clamp(ox, 40, width - 45);
    const gridColor = '#1e2b3d';
    const axisColor = '#657891';
    ctx.textAlign = 'center';
    const firstX = Math.ceil(-ox / dx), lastX = Math.floor((width - ox) / dx);
    const firstY = Math.ceil(-oy / dx), lastY = Math.floor((height - oy) / dx);
    for (let i = 0; i <= lastX - firstX; i++) {
      const x = ox + (firstX + i) * dx;
      this.line([x, 12], [x, height - 12], gridColor);
      this.line([x, ay - 3], [x, ay + 3], axisColor);
      ctx.fillStyle = '#9cacc2';
      if (x > 20 && x < width - 50) ctx.fillText(tickText((firstX + i) * interval), x, ay + 16);
    }
    if (two) {
      ctx.textAlign = 'right';
      for (let i = 0; i <= lastY - firstY; i++) {
        const y = oy + (firstY + i) * dx;
        this.line([14, y], [width - 14, y], gridColor);
        this.line([ax - 3, y], [ax + 3, y], axisColor);
        ctx.fillStyle = '#9cacc2';
        if (y > 24 && y < height - 14 && Math.abs(y - ay) > 24) {
          ctx.fillText(tickText(-(firstY + i) * interval), ax - 10, y);
        }
      }
      this.line([ax, 10], [ax, height - 10], axisColor);
      this.line([ax - 4, 16], [ax, 10], axisColor);
      this.line([ax + 4, 16], [ax, 10], axisColor);
      ctx.textAlign = 'left';
      ctx.fillStyle = '#c0ccdf';
      ctx.fillText('Y (mm)', ax + 10, 14);
    }
    this.line([10, ay], [width - 10, ay], axisColor);
    this.line([width - 16, ay - 4], [width - 10, ay], axisColor);
    this.line([width - 16, ay + 4], [width - 10, ay], axisColor);
    ctx.fillStyle = '#c0ccdf';
    ctx.textAlign = 'right';
    ctx.fillText('X (mm)', width - 10, ay - 14);
  }

  floorGrid() {
    const { ctx, low, high } = this;
    const loc = (x, y, z) => this.toPixel(new Vector3(x, y, z).applyMatrix4(iso));
    const origin = loc(low.x, low.y, low.z);
    const tick = stepSize(55 / this.scale);
    const grid = '#28374c';
    ctx.textAlign = 'center';
    ctx.fillStyle = '#95a8c5';
    for (const axis of ['x', 'y', 'z']) {
      const start = Math.ceil(low[axis] / tick);
      const end = Math.floor(high[axis] / tick);
      const stride = Math.max(1, Math.ceil((end - start) / 100));
      for (let j = 0; j <= end - start; j += stride) {
        const v = (start + j) * tick;
        const a = low.clone();
        a[axis] = v;
        const b = a.clone();
        b[axis === 'x' ? 'y' : 'x'] = high[axis === 'x' ? 'y' : 'x'];
        const pt = loc(...a);
        if (axis !== 'z') this.line(pt, loc(...b), grid);
        if (Math.abs(v - low[axis]) * this.scale > 23 && (high[axis] - v) * this.scale > 18) {
          const label = axis === 'z' ? pt : loc(...b);
          ctx.fillText(tickText(v), label[0] - (axis === 'z' ? 20 : 0), label[1] + (axis === 'z' ? 0 : 13));
        }
      }
    }
    for (const [axis, color] of [['x','#48e2cf'],['y','#ffa270'],['z','#be99ff']]) {
      const end = low.clone();
      end[axis] = high[axis];
      const p = loc(...end);
      this.line(origin, p, color + 'b0');
      ctx.fillStyle = color;
      ctx.fillText(axis.toUpperCase() + ' (mm)', p[0], p[1] - 14);
    }
  }

  drawTrail(end) {
    const { ctx, points, data, time, trail, scale, ox, oy } = this;
    ctx.save();
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    // Age, not pulse count, determines the brightness of each path segment.
    const bands = 70;
    let start = Math.max(1, upperBound(data.time, time - trail));
    for (let band = 1; band <= bands && start <= end; band++) {
      const boundary = time - trail * (1 - band / bands);
      const stop = Math.min(end + 1, upperBound(data.time, boundary));
      if (stop <= start) continue;
      const path = new Path2D();
      path.moveTo(ox + points[start - 1].x * scale, oy - points[start - 1].y * scale);
      for (let j = start; j < stop; j++) {
        path.lineTo(ox + points[j].x * scale, oy - points[j].y * scale);
      }
      ctx.globalAlpha = (band / bands) ** .82;
      ctx.strokeStyle = '#15edcf18';
      ctx.lineWidth = 10;
      ctx.stroke(path);
      ctx.strokeStyle = '#1cefcf38';
      ctx.lineWidth = 5;
      ctx.stroke(path);
      ctx.strokeStyle = '#44ffe0';
      ctx.lineWidth = 2.6;
      ctx.stroke(path);
      start = stop;
    }
    ctx.restore();
  }

  marker(x, y) {
    const ctx = this.ctx;
    const glow = ctx.createRadialGradient(x, y, 0, x, y, 27);
    glow.addColorStop(0, '#2cfedeaa');
    glow.addColorStop(1, '#2af5df00');
    for (const [r, color] of [[27, glow], [12, '#3ffce83a'], [7, '#43ffe7'], [4.4, '#ffffff']]) {
      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.fillStyle = color;
      ctx.fill();
    }
  }
}
