precision mediump float;
varying vec2 v_uv;
uniform sampler2D u_tex;
uniform float u_time;
void main() {
  vec4 c = texture2D(u_tex, v_uv);
  float beam = smoothstep(0.03, 0.0, abs(v_uv.x - (0.25 + 0.35 * v_uv.y) - 0.01 * sin(u_time)));
  float bokeh = 0.0;
  for (int i = 0; i < 6; i++) {
    float a = float(i) / 6.0 * 6.28318;
    vec2 p = v_uv - vec2(0.7, 0.3) - 0.04 * vec2(cos(a), sin(a));
    bokeh += smoothstep(0.02, 0.0, length(p));
  }
  c.rgb += vec3(1.0, 0.95, 0.8) * beam * 0.25 + vec3(1.0, 0.9, 0.7) * bokeh * 0.08;
  gl_FragColor = c;
}
