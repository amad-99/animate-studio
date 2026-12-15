precision mediump float;
varying vec2 v_uv;
uniform sampler2D u_tex;
uniform float u_time;
void main() {
  vec3 acc = vec3(0.0);
  float wsum = 0.0;
  for (int y = -2; y <= 2; y++) {
    for (int x = -2; x <= 2; x++) {
      vec2 o = vec2(float(x), float(y)) / vec2(640.0, 360.0);
      vec3 s = texture2D(u_tex, v_uv + o).rgb;
      float w = 1.0 / (1.0 + float(x*x + y*y));
      acc += s * w; wsum += w;
    }
  }
  vec3 soft = acc / wsum;
  vec4 c = texture2D(u_tex, v_uv);
  gl_FragColor = vec4(mix(c.rgb, soft, 0.55), c.a);
}
