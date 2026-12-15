import React, { useEffect, useRef } from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";

const VERT = `
attribute vec2 a_pos;
varying vec2 v_uv;
void main() {
  v_uv = a_pos * 0.5 + 0.5;
  gl_Position = vec4(a_pos, 0.0, 1.0);
}
`;

/** Minimal procedural fragment used when .frag files aren't loaded via bundler. */
const FALLBACK_FRAG: Record<string, string> = {
  film_finish: `
precision mediump float;
varying vec2 v_uv;
uniform float u_time;
void main() {
  vec2 uv = v_uv;
  float g = fract(sin(dot(uv * u_time, vec2(12.9898,78.233))) * 43758.5453);
  vec3 col = mix(vec3(0.05,0.07,0.1), vec3(0.9,0.85,0.75), uv.y);
  col += (g - 0.5) * 0.04;
  float vig = smoothstep(1.2, 0.4, length(uv - 0.5));
  gl_FragColor = vec4(col * vig, 0.18);
}
`,
  halation: `
precision mediump float;
varying vec2 v_uv;
uniform float u_time;
void main() {
  float d = length(v_uv - vec2(0.5, 0.35));
  float h = smoothstep(0.55, 0.0, d) * 0.25;
  gl_FragColor = vec4(1.0, 0.55, 0.25, h);
}
`,
  cel_outline: `
precision mediump float;
varying vec2 v_uv;
void main() {
  float e = abs(dFdx(v_uv.x)) + abs(dFdy(v_uv.y));
  float rim = smoothstep(0.02, 0.0, min(min(v_uv.x, 1.0-v_uv.x), min(v_uv.y, 1.0-v_uv.y)));
  gl_FragColor = vec4(0.05, 0.04, 0.03, rim * 0.35);
}
`,
  shinkai_light: `
precision mediump float;
varying vec2 v_uv;
uniform float u_time;
void main() {
  float beam = smoothstep(0.02, 0.0, abs(v_uv.x - (0.3 + 0.2 * v_uv.y) - 0.02 * sin(u_time)));
  gl_FragColor = vec4(1.0, 0.95, 0.8, beam * 0.2);
}
`,
  water_ripple: `
precision mediump float;
varying vec2 v_uv;
uniform float u_time;
void main() {
  float y = smoothstep(0.55, 1.0, v_uv.y);
  float r = sin((v_uv.x * 30.0) + u_time * 3.0) * 0.5 + 0.5;
  gl_FragColor = vec4(0.4, 0.7, 0.9, y * r * 0.15);
}
`,
  wind_foliage: `
precision mediump float;
varying vec2 v_uv;
uniform float u_time;
void main() {
  float n = sin(v_uv.x * 20.0 + u_time) * sin(v_uv.y * 15.0 - u_time * 0.7);
  gl_FragColor = vec4(0.2, 0.45, 0.2, max(0.0, n) * 0.08);
}
`,
  ghibli_paint: `
precision mediump float;
varying vec2 v_uv;
void main() {
  vec3 a = vec3(0.55, 0.72, 0.9);
  vec3 b = vec3(0.95, 0.88, 0.7);
  gl_FragColor = vec4(mix(a, b, v_uv.y), 0.12);
}
`,
  jojo_palette: `
precision mediump float;
varying vec2 v_uv;
uniform float u_time;
void main() {
  float p = step(0.5, fract(v_uv.x * 2.0 + u_time * 0.1));
  vec3 c = mix(vec3(0.9, 0.2, 0.55), vec3(0.15, 0.75, 0.85), p);
  gl_FragColor = vec4(c, 0.12);
}
`,
  cinema_lens: `
precision mediump float;
varying vec2 v_uv;
void main() {
  float d = length(v_uv - 0.5);
  float soft = smoothstep(0.35, 0.85, d);
  gl_FragColor = vec4(0.0, 0.0, 0.0, soft * 0.35);
}
`,
};

function compile(gl: WebGLRenderingContext, type: number, src: string) {
  const s = gl.createShader(type)!;
  gl.shaderSource(s, src);
  gl.compileShader(s);
  return s;
}

export const ShaderCanvas: React.FC<{
  passes?: string[];
  styleName?: string;
  depthParallax?: number;
}> = ({ passes = ["film_finish"], depthParallax = 0 }) => {
  const ref = useRef<HTMLCanvasElement>(null);
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    canvas.width = width;
    canvas.height = height;
    const gl = canvas.getContext("webgl", { premultipliedAlpha: false, alpha: true });
    if (!gl) return;

    const pass = passes[0] || "film_finish";
    const fragSrc = FALLBACK_FRAG[pass] || FALLBACK_FRAG.film_finish;
    const vs = compile(gl, gl.VERTEX_SHADER, VERT);
    const fs = compile(gl, gl.FRAGMENT_SHADER, fragSrc);
    const prog = gl.createProgram()!;
    gl.attachShader(prog, vs);
    gl.attachShader(prog, fs);
    gl.linkProgram(prog);
    gl.useProgram(prog);

    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    const loc = gl.getAttribLocation(prog, "a_pos");
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    const uTime = gl.getUniformLocation(prog, "u_time");
    gl.uniform1f(uTime, frame / fps + depthParallax * 0.01);
    gl.viewport(0, 0, width, height);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  }, [frame, fps, width, height, passes, depthParallax]);

  return (
    <AbsoluteFill style={{ pointerEvents: "none", mixBlendMode: "normal" }}>
      <canvas ref={ref} style={{ width: "100%", height: "100%" }} />
    </AbsoluteFill>
  );
};
