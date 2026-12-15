precision mediump float;
varying vec2 v_uv;
uniform sampler2D u_tex;
uniform float u_time;
void main() {
  vec2 uv = v_uv;
  if (uv.y > 0.55) {
    float w = sin(uv.x * 40.0 + u_time * 4.0) * 0.004;
    uv.x += w * (uv.y - 0.55);
  }
  vec4 c = texture2D(u_tex, uv);
  float shimmer = sin(uv.x * 60.0 + u_time * 5.0) * 0.5 + 0.5;
  c.rgb += vec3(0.05, 0.08, 0.12) * shimmer * step(0.55, v_uv.y);
  gl_FragColor = c;
}
