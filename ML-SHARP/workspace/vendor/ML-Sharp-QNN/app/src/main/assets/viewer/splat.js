// Minimal 3D Gaussian Splatting viewer (WebGL2, no dependencies).
// Reads SHARP / 3DGS PLY files (binary_little_endian, 14 float properties per vertex),
// uploads splats into float textures, and renders instanced screen-space quads with
// depth sorting (painter's algorithm) so alpha blending stays correct.

const VERT = `#version 300 es
precision highp float;
precision highp int;
precision highp sampler2D;
precision highp usampler2D;

uniform sampler2D uTex0;   // x y z alpha0
uniform sampler2D uTex1;   // r g b _
uniform sampler2D uTex2;   // A row 0
uniform sampler2D uTex3;   // A row 1
uniform sampler2D uTex4;   // A row 2
uniform usampler2D uOrder;
uniform mat4 uView;
uniform vec2 uFocal;     // fx, fy in pixels
uniform vec2 uPrincipal; // cx, cy in pixels
uniform vec2 uViewport;
uniform int uTexWidth;

in vec2 aCorner;

out vec4 vColor;
out vec2 vLocal;

void main() {
  int order = int(texelFetch(uOrder, ivec2(gl_InstanceID % uTexWidth, gl_InstanceID / uTexWidth), 0).r);
  ivec2 t = ivec2(order % uTexWidth, order / uTexWidth);

  vec4 t0 = texelFetch(uTex0, t, 0);
  vec4 t1 = texelFetch(uTex1, t, 0);
  vec3 a0 = texelFetch(uTex2, t, 0).xyz;
  vec3 a1 = texelFetch(uTex3, t, 0).xyz;
  vec3 a2 = texelFetch(uTex4, t, 0).xyz;

  vec3 cam = (uView * vec4(t0.xyz, 1.0)).xyz;
  float d = -cam.z;
  if (d < 0.08) {
    gl_Position = vec4(3.0, 3.0, 3.0, 1.0);
    vColor = vec4(0.0);
    vLocal = vec2(0.0);
    return;
  }

  vec2 p = vec2(uFocal.x * cam.x / d + uPrincipal.x,
                uFocal.y * cam.y / d + uPrincipal.y);

  mat3 R = mat3(uView);
  vec3 row0 = vec3(R[0][0], R[1][0], R[2][0]);
  vec3 row1 = vec3(R[0][1], R[1][1], R[2][1]);
  vec3 row2 = vec3(R[0][2], R[1][2], R[2][2]);

  vec3 j0 = vec3(uFocal.x / d, 0.0, uFocal.x * cam.x / (d * d));
  vec3 j1 = vec3(0.0, uFocal.y / d, uFocal.y * cam.y / (d * d));

  vec3 T0 = j0.x * row0 + j0.y * row1 + j0.z * row2;
  vec3 T1 = j1.x * row0 + j1.y * row1 + j1.z * row2;

  vec2 b0 = vec2(dot(T0, a0), dot(T1, a0));
  vec2 b1 = vec2(dot(T0, a1), dot(T1, a1));
  vec2 b2 = vec2(dot(T0, a2), dot(T1, a2));

  float c00 = b0.x * b0.x + b1.x * b1.x + b2.x * b2.x + 0.3;
  float c01 = b0.x * b0.y + b1.x * b1.y + b2.x * b2.y;
  float c11 = b0.y * b0.y + b1.y * b1.y + b2.y * b2.y + 0.3;

  float mid = 0.5 * (c00 + c11);
  float det = c00 * c11 - c01 * c01;
  float rad = sqrt(max(0.05, mid * mid - det));
  float l1 = mid + rad;
  float l2 = max(mid - rad, 0.05);

  vec2 e1 = abs(c01) > 1e-7
    ? normalize(vec2(c01, l1 - c00))
    : (c00 >= c11 ? vec2(1.0, 0.0) : vec2(0.0, 1.0));
  vec2 e2 = vec2(-e1.y, e1.x);

  vec2 offset = aCorner.x * sqrt(l1) * 3.0 * e1 + aCorner.y * sqrt(l2) * 3.0 * e2;
  vec2 pos = p + offset;

  gl_Position = vec4(pos.x / uViewport.x * 2.0 - 1.0,
                     1.0 - pos.y / uViewport.y * 2.0, 0.0, 1.0);

  float alpha = t0.w;
  vColor = vec4(t1.rgb * alpha, alpha);
  vLocal = aCorner * 3.0;
}
`;

const FRAG = `#version 300 es
precision highp float;
in vec4 vColor;
in vec2 vLocal;
out vec4 fragColor;

void main() {
  float g = exp(-0.5 * dot(vLocal, vLocal));
  float a = vColor.a * g;
  if (a < 0.0039) discard;
  fragColor = vec4(vColor.rgb * g, a);
}
`;

const CORNERS = new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]);
const SH_C0 = 0.28209479177387814;
const SIZES = {
  float: 4, float32: 4, double: 8,
  uchar: 1, uint8: 1, char: 1, int8: 1,
  short: 2, int16: 2, ushort: 2, uint16: 2,
  int: 4, int32: 4, uint: 4, uint32: 4,
};
const REQUIRED = ['x', 'y', 'z', 'f_dc_0', 'f_dc_1', 'f_dc_2', 'opacity',
                  'scale_0', 'scale_1', 'scale_2', 'rot_0', 'rot_1', 'rot_2', 'rot_3'];

const sigmoid = (x) => 1 / (1 + Math.exp(-x));
const fit = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

function parsePly(buffer) {
  const bytes = new Uint8Array(buffer);
  const head = new TextDecoder('ascii').decode(bytes.subarray(0, Math.min(bytes.length, 1 << 20)));
  const endIdx = head.indexOf('end_header');
  if (endIdx < 0) throw new Error('不是有效的 PLY（缺少 end_header）');
  const newlineAfter = head.indexOf('\n', endIdx);
  const headerText = head.slice(0, newlineAfter + 1);
  const bodyOffset = newlineAfter + 1;

  let format = null;
  let vertexCount = 0;
  let currentElement = null;
  const props = [];

  for (const rawLine of headerText.split(/\r?\n/)) {
    const parts = rawLine.trim().split(/\s+/);
    if (parts[0] === 'format') format = parts[1];
    else if (parts[0] === 'element') {
      currentElement = parts[1];
      if (currentElement === 'vertex') vertexCount = parseInt(parts[2], 10);
    } else if (parts[0] === 'property' && currentElement === 'vertex') {
      if (parts[1] === 'list') throw new Error('不支持 list 类型的顶点属性');
      props.push({ type: parts[1], name: parts[2] });
    }
  }

  if (format !== 'binary_little_endian') throw new Error(`不支持的 PLY 格式：${format}`);
  if (!vertexCount) throw new Error('PLY 中没有顶点');

  let stride = 0;
  const offsets = new Map();
  for (const prop of props) {
    const size = SIZES[prop.type];
    if (!size) throw new Error(`不支持的属性类型：${prop.type}`);
    offsets.set(prop.name, { offset: stride, size });
    stride += size;
  }
  for (const name of REQUIRED) {
    if (!offsets.has(name)) throw new Error(`缺少顶点属性：${name}`);
  }
  if (bodyOffset + vertexCount * stride > bytes.length) {
    throw new Error(`PLY 数据不完整：需要 ${bodyOffset + vertexCount * stride} 字节，实际 ${bytes.length}`);
  }

  return { buffer, bodyOffset, vertexCount, stride, offsets };
}

function buildSplatData(ply) {
  const { buffer, bodyOffset, vertexCount, stride, offsets } = ply;
  const view = new DataView(buffer);
  const at = (name, i) => view.getFloat32(bodyOffset + i * stride + offsets.get(name).offset, true);

  const centers = new Float32Array(vertexCount * 3);
  const colors = new Float32Array(vertexCount * 4); // rgb + alpha0
  const mats = new Float32Array(vertexCount * 9);   // A = R * diag(scale)

  for (let i = 0; i < vertexCount; i++) {
    centers[i * 3] = at('x', i);
    centers[i * 3 + 1] = at('y', i);
    centers[i * 3 + 2] = at('z', i);

    colors[i * 4] = Math.max(0, SH_C0 * at('f_dc_0', i) + 0.5);
    colors[i * 4 + 1] = Math.max(0, SH_C0 * at('f_dc_1', i) + 0.5);
    colors[i * 4 + 2] = Math.max(0, SH_C0 * at('f_dc_2', i) + 0.5);
    colors[i * 4 + 3] = fit(sigmoid(at('opacity', i)), 0.004, 0.99);

    const sx = Math.exp(at('scale_0', i));
    const sy = Math.exp(at('scale_1', i));
    const sz = Math.exp(at('scale_2', i));

    let w = at('rot_0', i), rx = at('rot_1', i), ry = at('rot_2', i), rz = at('rot_3', i);
    const n = Math.hypot(w, rx, ry, rz) || 1;
    w /= n; rx /= n; ry /= n; rz /= n;

    const r00 = 1 - 2 * (ry * ry + rz * rz), r01 = 2 * (rx * ry - w * rz), r02 = 2 * (rx * rz + w * ry);
    const r10 = 2 * (rx * ry + w * rz), r11 = 1 - 2 * (rx * rx + rz * rz), r12 = 2 * (ry * rz - w * rx);
    const r20 = 2 * (rx * rz - w * ry), r21 = 2 * (ry * rz + w * rx), r22 = 1 - 2 * (rx * rx + ry * ry);

    const m = i * 9;
    mats[m] = r00 * sx; mats[m + 1] = r01 * sy; mats[m + 2] = r02 * sz;
    mats[m + 3] = r10 * sx; mats[m + 4] = r11 * sy; mats[m + 5] = r12 * sz;
    mats[m + 6] = r20 * sx; mats[m + 7] = r21 * sy; mats[m + 8] = r22 * sz;
  }

  return { centers, colors, mats };
}

class Viewer {
  constructor(canvas) {
    this.canvas = canvas;
    this.gl = canvas.getContext('webgl2', {
      alpha: false, antialias: false, depth: false, premultipliedAlpha: true,
      powerPreference: 'high-performance',
    });
    if (!this.gl) throw new Error('此浏览器不支持 WebGL2');

    this.count = 0;
    this.sortedDirty = false;
    this.sceneSize = 1;
    this.pixelScale = 1;
    this.camera = { yaw: 0, pitch: 0, distance: 6, target: [0, 0, 4], fov: 60 };
    this.stats = { drawMs: 0, sortMs: 0 };
    this.clearColor = new URLSearchParams(location.search).has('debug')
      ? [1, 0, 1, 1]
      : [0.043, 0.043, 0.063, 1];
  }

  initGL() {
    const gl = this.gl;
    const compile = (type, src) => {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, src);
      gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
        throw new Error(gl.getShaderInfoLog(shader) || '着色器编译失败');
      }
      return shader;
    };

    const program = gl.createProgram();
    gl.attachShader(program, compile(gl.VERTEX_SHADER, VERT));
    gl.attachShader(program, compile(gl.FRAGMENT_SHADER, FRAG));
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
      throw new Error(gl.getProgramInfoLog(program) || '着色器链接失败');
    }
    this.program = program;

    const loc = {};
    for (const name of ['uTex0', 'uTex1', 'uTex2', 'uTex3', 'uTex4', 'uOrder', 'uView',
                        'uFocal', 'uPrincipal', 'uViewport', 'uTexWidth']) {
      loc[name] = gl.getUniformLocation(program, name);
    }
    this.loc = loc;

    const vao = gl.createVertexArray();
    gl.bindVertexArray(vao);
    const buffer = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.bufferData(gl.ARRAY_BUFFER, CORNERS, gl.STATIC_DRAW);
    const cornerLoc = gl.getAttribLocation(program, 'aCorner');
    gl.enableVertexAttribArray(cornerLoc);
    gl.vertexAttribPointer(cornerLoc, 2, gl.FLOAT, false, 0, 0);
    this.vao = vao;

    gl.disable(gl.DEPTH_TEST);
    gl.disable(gl.CULL_FACE);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  }

  makeTexture(data, width, height, internalFormat, format, type) {
    const gl = this.gl;
    const tex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.texImage2D(gl.TEXTURE_2D, 0, internalFormat, width, height, 0, format, type, data);
    return tex;
  }

  upload(splats) {
    const gl = this.gl;
    const count = splats.centers.length / 3;
    this.count = count;

    const maxTex = gl.getParameter(gl.MAX_TEXTURE_SIZE);
    const width = Math.min(2048, maxTex);
    const height = Math.ceil(count / width);
    if (height > maxTex) throw new Error(`顶点过多（${count}），超出 GPU 纹理上限`);
    this.texWidth = width;

    const pack = (source, components, stride, extra) => {
      const out = new Float32Array(width * height * 4);
      for (let i = 0; i < count; i++) {
        const dst = i * 4;
        const src = i * stride;
        for (let c = 0; c < components; c++) out[dst + c] = source[src + c];
        for (let c = components; c < 4; c++) out[dst + c] = extra;
      }
      return out;
    };

    const tex0 = new Float32Array(width * height * 4);
    for (let i = 0; i < count; i++) {
      tex0[i * 4] = splats.centers[i * 3];
      tex0[i * 4 + 1] = splats.centers[i * 3 + 1];
      tex0[i * 4 + 2] = splats.centers[i * 3 + 2];
      tex0[i * 4 + 3] = splats.colors[i * 4 + 3];
    }

    const mats = splats.mats;
    const row0 = new Float32Array(count * 3);
    const row1 = new Float32Array(count * 3);
    const row2 = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      const m = i * 9;
      row0[i * 3] = mats[m]; row0[i * 3 + 1] = mats[m + 1]; row0[i * 3 + 2] = mats[m + 2];
      row1[i * 3] = mats[m + 3]; row1[i * 3 + 1] = mats[m + 4]; row1[i * 3 + 2] = mats[m + 5];
      row2[i * 3] = mats[m + 6]; row2[i * 3 + 1] = mats[m + 7]; row2[i * 3 + 2] = mats[m + 8];
    }

    this.tex0 = this.makeTexture(tex0, width, height, gl.RGBA32F, gl.RGBA, gl.FLOAT);
    this.tex1 = this.makeTexture(pack(splats.colors, 3, 4, 0), width, height, gl.RGBA32F, gl.RGBA, gl.FLOAT);
    this.tex2 = this.makeTexture(pack(row0, 3, 3, 0), width, height, gl.RGBA32F, gl.RGBA, gl.FLOAT);
    this.tex3 = this.makeTexture(pack(row1, 3, 3, 0), width, height, gl.RGBA32F, gl.RGBA, gl.FLOAT);
    this.tex4 = this.makeTexture(pack(row2, 3, 3, 0), width, height, gl.RGBA32F, gl.RGBA, gl.FLOAT);

    this.orderData = new Uint32Array(width * height);
    this.order = this.makeTexture(this.orderData, width, height, gl.R32UI, gl.RED_INTEGER, gl.UNSIGNED_INT);

    this.centers = splats.centers;
    this.keys = new Uint32Array(count);
    this.tmpKeys = new Uint32Array(count);
    this.permA = new Uint32Array(count);
    this.permB = new Uint32Array(count);

    const min = [Infinity, Infinity, Infinity];
    const max = [-Infinity, -Infinity, -Infinity];
    for (let i = 0; i < count; i++) {
      for (let k = 0; k < 3; k++) {
        const v = splats.centers[i * 3 + k];
        if (v < min[k]) min[k] = v;
        if (v > max[k]) max[k] = v;
      }
    }
    const size = Math.max(max[0] - min[0], max[1] - min[1], max[2] - min[2]) || 1;
    this.sceneSize = size;
    this.bounds = { min, max };
    this.camera.target = [(min[0] + max[0]) / 2, (min[1] + max[1]) / 2, (min[2] + max[2]) / 2];
    this.resetView();
  }

  resetView() {
    // SHARP scenes are reconstructed from a single pinhole camera that sits at the
    // world origin looking down +z, so start exactly there to match the input photo.
    this.camera.yaw = 0;
    this.camera.pitch = 0;
    const bounds = this.bounds;
    if (bounds) {
      const zMid = (bounds.min[2] + bounds.max[2]) / 2;
      this.camera.target = [0, 0, zMid];
      this.camera.distance = Math.max(0.25 * this.sceneSize, zMid);
    } else {
      this.camera.distance = this.sceneSize * 1.2;
    }
    this.sortedDirty = true;
  }

  cameraBasis() {
    const cam = this.camera;
    const cp = Math.cos(cam.pitch), sp = Math.sin(cam.pitch);
    const cy = Math.cos(cam.yaw), sy = Math.sin(cam.yaw);
    // SHARP scenes follow the OpenCV camera convention: x right, y down, z forward.
    // Pitch rotates about the (flipped) world up axis so that dragging feels natural.
    const fwd = [sy * cp, -sp, cy * cp];
    const eye = [
      cam.target[0] - fwd[0] * cam.distance,
      cam.target[1] - fwd[1] * cam.distance,
      cam.target[2] - fwd[2] * cam.distance,
    ];
    return { fwd, eye };
  }

  sort() {
    const started = performance.now();
    const n = this.count;
    const centers = this.centers;
    const keys = this.keys;
    const { fwd, eye } = this.cameraBasis();
    const scale = 1 / (this.camera.distance + this.sceneSize * 2);

    for (let i = 0; i < n; i++) {
      const dx = centers[i * 3] - eye[0];
      const dy = centers[i * 3 + 1] - eye[1];
      const dz = centers[i * 3 + 2] - eye[2];
      const d = dx * fwd[0] + dy * fwd[1] + dz * fwd[2];
      const norm = fit(d * scale, 0, 1);
      keys[i] = 0xffffffff - Math.round(norm * 16777215) * 256; // ascending => far to near
    }

    for (let i = 0; i < n; i++) this.permA[i] = i;

    let srcPerm = this.permA;
    let dstPerm = this.permB;
    let srcKeys = keys;
    let dstKeys = this.tmpKeys;
    const counts = new Uint32Array(256);

    for (let shift = 0; shift < 32; shift += 8) {
      counts.fill(0);
      for (let i = 0; i < n; i++) counts[(srcKeys[i] >>> shift) & 0xff]++;
      let sum = 0;
      for (let b = 0; b < 256; b++) { const c = counts[b]; counts[b] = sum; sum += c; }
      for (let i = 0; i < n; i++) {
        const k = srcKeys[i];
        const pos = counts[(k >>> shift) & 0xff]++;
        dstKeys[pos] = k;
        dstPerm[pos] = srcPerm[i];
      }
      let tmp = srcPerm; srcPerm = dstPerm; dstPerm = tmp;
      tmp = srcKeys; srcKeys = dstKeys; dstKeys = tmp;
    }

    const gl = this.gl;
    gl.bindTexture(gl.TEXTURE_2D, this.order);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, this.texWidth, Math.ceil(n / this.texWidth),
                     gl.RED_INTEGER, gl.UNSIGNED_INT, srcPerm);
    this.sortedDirty = false;
    this.stats.sortMs = performance.now() - started;
  }

  resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2) * this.pixelScale;
    const w = Math.max(1, Math.floor(this.canvas.clientWidth * dpr));
    const h = Math.max(1, Math.floor(this.canvas.clientHeight * dpr));
    if (this.canvas.width !== w || this.canvas.height !== h) {
      this.canvas.width = w;
      this.canvas.height = h;
    }
    this.width = w;
    this.height = h;
  }

  viewMatrix() {
    const { fwd, eye } = this.cameraBasis();
    const zAxis = [-fwd[0], -fwd[1], -fwd[2]];
    const up = [0, -1, 0];
    let xAxis = [
      zAxis[1] * up[2] - zAxis[2] * up[1],
      zAxis[2] * up[0] - zAxis[0] * up[2],
      zAxis[0] * up[1] - zAxis[1] * up[0],
    ];
    const xn = Math.hypot(xAxis[0], xAxis[1], xAxis[2]) || 1;
    xAxis = xAxis.map((v) => v / xn);
    const yAxis = [
      zAxis[1] * xAxis[2] - zAxis[2] * xAxis[1],
      zAxis[2] * xAxis[0] - zAxis[0] * xAxis[2],
      zAxis[0] * xAxis[1] - zAxis[1] * xAxis[0],
    ];
    const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

    return new Float32Array([
      xAxis[0], yAxis[0], zAxis[0], 0,
      xAxis[1], yAxis[1], zAxis[1], 0,
      xAxis[2], yAxis[2], zAxis[2], 0,
      -dot(xAxis, eye), -dot(yAxis, eye), -dot(zAxis, eye), 1,
    ]);
  }

  render() {
    const gl = this.gl;
    if (!this.count) return;
    this.resize();
    if (this.sortedDirty) this.sort();

    const focal = 0.5 * this.height / Math.tan((this.camera.fov * Math.PI) / 360);

    gl.viewport(0, 0, this.width, this.height);
    gl.clearColor(...this.clearColor);
    gl.clear(gl.COLOR_BUFFER_BIT);

    gl.useProgram(this.program);
    gl.bindVertexArray(this.vao);

    const units = [[this.loc.uTex0, this.tex0], [this.loc.uTex1, this.tex1],
                   [this.loc.uTex2, this.tex2], [this.loc.uTex3, this.tex3],
                   [this.loc.uTex4, this.tex4], [this.loc.uOrder, this.order]];
    units.forEach(([location, tex], i) => {
      gl.activeTexture(gl.TEXTURE0 + i);
      gl.bindTexture(gl.TEXTURE_2D, tex);
      gl.uniform1i(location, i);
    });

    gl.uniformMatrix4fv(this.loc.uView, false, this.viewMatrix());
    gl.uniform2f(this.loc.uFocal, focal, focal);
    gl.uniform2f(this.loc.uPrincipal, this.width / 2, this.height / 2);
    gl.uniform2f(this.loc.uViewport, this.width, this.height);
    gl.uniform1i(this.loc.uTexWidth, this.texWidth);

    const start = performance.now();
    gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, this.count);
    this.stats.drawMs = performance.now() - start;
  }
}

// ------------------------------------------------------------------- controls

function attachControls(viewer) {
  const canvas = viewer.canvas;
  const pointers = new Map();
  let last = null;
  let lastPinch = 0;
  let lastMid = null;

  canvas.addEventListener('pointerdown', (e) => {
    canvas.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pointers.size === 1) last = { x: e.clientX, y: e.clientY };
  });

  canvas.addEventListener('pointermove', (e) => {
    if (!pointers.has(e.pointerId)) return;
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });

    if (pointers.size === 1 && last) {
      const dx = e.clientX - last.x;
      const dy = e.clientY - last.y;
      last = { x: e.clientX, y: e.clientY };
      viewer.camera.yaw -= dx * 0.006;
      viewer.camera.pitch = fit(viewer.camera.pitch - dy * 0.006, -1.45, 1.45);
      viewer.sortedDirty = true;
    } else if (pointers.size >= 2) {
      const points = [...pointers.values()];
      const dist = Math.hypot(points[0].x - points[1].x, points[0].y - points[1].y);
      const mid = { x: (points[0].x + points[1].x) / 2, y: (points[0].y + points[1].y) / 2 };
      if (lastPinch) {
        viewer.camera.distance = fit(viewer.camera.distance / (dist / lastPinch),
                                     viewer.sceneSize * 0.05, viewer.sceneSize * 6);
      }
      if (lastMid) {
        const scale = viewer.camera.distance * 0.0016;
        const cam = viewer.camera;
        const cy = Math.cos(cam.yaw), sy = Math.sin(cam.yaw);
        cam.target[0] += (mid.x - lastMid.x) * scale * cy;
        cam.target[1] -= (mid.y - lastMid.y) * scale;
        cam.target[2] -= (mid.x - lastMid.x) * scale * sy;
      }
      lastPinch = dist;
      lastMid = mid;
      viewer.sortedDirty = true;
    }
  });

  const release = (e) => {
    pointers.delete(e.pointerId);
    if (pointers.size === 0) { last = null; lastPinch = 0; lastMid = null; }
  };
  canvas.addEventListener('pointerup', release);
  canvas.addEventListener('pointercancel', release);
  canvas.addEventListener('pointerleave', release);

  canvas.addEventListener('wheel', (e) => {
    e.preventDefault();
    const factor = e.deltaY > 0 ? 1.1 : 1 / 1.1;
    viewer.camera.distance = fit(viewer.camera.distance * factor,
                                 viewer.sceneSize * 0.05, viewer.sceneSize * 6);
    viewer.sortedDirty = true;
  }, { passive: false });
}

// ---------------------------------------------------------------------- boot

const ui = {
  overlay: document.getElementById('overlay'),
  msg: document.getElementById('msg'),
  progress: document.getElementById('progress'),
  err: document.getElementById('err'),
  stats: document.getElementById('stats'),
  fps: document.getElementById('fps'),
  title: document.getElementById('title'),
  btnReset: document.getElementById('btnReset'),
  btnQuality: document.getElementById('btnQuality'),
  btnOpen: document.getElementById('btnOpen'),
  file: document.getElementById('file'),
};

const QUALITY = [
  { name: '画质：高', scale: 1 },
  { name: '画质：中', scale: 0.7 },
  { name: '画质：省电', scale: 0.5 },
];
let qualityIndex = 0;

window.addEventListener('error', (event) => {
  ui.err.textContent = String(event.message || event.error || '脚本错误');
  ui.overlay.classList.remove('hidden');
  console.error(event.error || event.message);
});

let viewer;
try {
  viewer = new Viewer(document.getElementById('gl'));
  viewer.initGL();
} catch (error) {
  ui.err.textContent = String(error && error.message ? error.message : error);
  ui.overlay.classList.remove('hidden');
  throw error;
}
attachControls(viewer);
window.viewer = viewer;

ui.btnReset?.addEventListener('click', () => viewer.resetView());

ui.btnQuality?.addEventListener('click', () => {
  qualityIndex = (qualityIndex + 1) % QUALITY.length;
  ui.btnQuality.textContent = QUALITY[qualityIndex].name;
  viewer.pixelScale = QUALITY[qualityIndex].scale;
});

ui.btnOpen?.addEventListener('click', () => ui.file?.click());
ui.file?.addEventListener('change', async () => {
  const [file] = ui.file.files || [];
  if (!file) return;
  ui.overlay.classList.remove('hidden');
  ui.err.textContent = '';
  ui.msg.textContent = `读取 ${file.name}…`;
  try {
    await startWithBuffer(await file.arrayBuffer(), file.name);
  } catch (error) {
    fail(error);
  }
});

function fail(error) {
  console.error(error);
  ui.err.textContent = String(error && error.message ? error.message : error);
  ui.msg.textContent = '加载失败';
  ui.overlay.classList.remove('hidden');
}

async function startWithBuffer(buffer, label) {
  ui.msg.textContent = '解析 PLY…';
  const ply = parsePly(buffer);
  ui.msg.textContent = `构建 ${ply.vertexCount.toLocaleString()} 个高斯…`;
  await new Promise((resolve) => setTimeout(resolve, 16));
  const splats = buildSplatData(ply);
  viewer.upload(splats);
  ui.title.textContent = label;
  ui.overlay.classList.add('hidden');
  if (!loop.started) { loop.started = true; requestAnimationFrame(loop); }
}

async function startWithUrl(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`下载失败：HTTP ${response.status}`);
  const total = Number(response.headers.get('content-length') || 0);
  const reader = response.body.getReader();
  const chunks = [];
  let received = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    chunks.push(value);
    received += value.length;
    if (total) ui.progress.style.width = `${Math.round((received / total) * 100)}%`;
  }
  const merged = new Uint8Array(received);
  let offset = 0;
  for (const chunk of chunks) { merged.set(chunk, offset); offset += chunk.length; }
  const nameParam = new URLSearchParams(location.search).get('title');
  const fallback = url.split('/').pop().replace(/\.ply$/i, '');
  await startWithBuffer(merged.buffer, nameParam || fallback);
}

let frames = 0;
let fpsClock = performance.now();

function loop() {
  requestAnimationFrame(loop);
  viewer.render();
  frames++;
  const now = performance.now();
  if (now - fpsClock > 500) {
    const fps = (frames * 1000) / (now - fpsClock);
    frames = 0;
    fpsClock = now;
    ui.fps.textContent = `${fps.toFixed(0)} fps`;
    ui.stats.textContent = `顶点 ${viewer.count.toLocaleString()} · 距离 ${viewer.camera.distance.toFixed(2)}` +
      ` · 排序 ${viewer.stats.sortMs.toFixed(0)} ms · 绘制 ${viewer.stats.drawMs.toFixed(1)} ms`;
  }
}

const params = new URLSearchParams(location.search);
const initial = params.get('file') || 'p0-a.ply';
const initialPath = initial.startsWith('/') || initial.includes(':') ? initial : `/${initial}`;
startWithUrl(initialPath).catch(fail);
