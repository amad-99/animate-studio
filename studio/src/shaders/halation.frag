precision mediump float;
varying vec2 v_uv;
uniform sampler2D u_tex;
uniform float u_time;
void main() {
  vec4 c = texture2D(u_tex, v_uv);
  float hi = smoothstep(0.65, 0.95, dot(c.rgb, vec3(0.3, 0.5, 0.2)));
  vec3 warm = c.rgb + vec3(0.18, 0.06, 0.0) * hi;
  gl_FragColor = vec4(warm, c.a);
}
