precision mediump float;
varying vec2 v_uv;
uniform sampler2D u_tex;
uniform float u_time;
void main() {
  vec4 c = texture2D(u_tex, v_uv);
  float lum = dot(c.rgb, vec3(0.299, 0.587, 0.114));
  float band = floor(lum * 4.0) / 4.0;
  vec2 px = vec2(1.0 / 1280.0, 1.0 / 720.0);
  float gx = texture2D(u_tex, v_uv + vec2(px.x, 0.0)).r - texture2D(u_tex, v_uv - vec2(px.x, 0.0)).r;
  float gy = texture2D(u_tex, v_uv + vec2(0.0, px.y)).r - texture2D(u_tex, v_uv - vec2(0.0, px.y)).r;
  float edge = smoothstep(0.05, 0.2, abs(gx) + abs(gy));
  vec3 col = mix(vec3(band), vec3(0.05), edge);
  gl_FragColor = vec4(col, c.a);
}
