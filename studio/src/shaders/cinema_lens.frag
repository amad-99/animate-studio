precision mediump float;
varying vec2 v_uv;
uniform sampler2D u_tex;
uniform float u_time;
uniform sampler2D u_depth;
void main() {
  float d = texture2D(u_depth, v_uv).r;
  float focus = 0.45 + 0.1 * sin(u_time * 0.3);
  float coc = abs(d - focus);
  vec3 acc = texture2D(u_tex, v_uv).rgb;
  for (int i = 0; i < 4; i++) {
    float a = float(i) / 4.0 * 6.28318;
    acc += texture2D(u_tex, v_uv + vec2(cos(a), sin(a)) * coc * 0.01).rgb;
  }
  acc /= 5.0;
  float edgeSoft = smoothstep(0.3, 0.9, length(v_uv - 0.5));
  vec4 c = texture2D(u_tex, v_uv);
  gl_FragColor = vec4(mix(c.rgb, acc, edgeSoft), c.a);
}
