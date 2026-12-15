precision mediump float;
varying vec2 v_uv;
uniform sampler2D u_tex;
uniform float u_time;
void main() {
  vec4 c = texture2D(u_tex, v_uv);
  float beat = step(0.5, fract(u_time * 0.5));
  vec3 complement = vec3(1.0) - c.rgb;
  complement = mix(complement, vec3(complement.b, complement.r, complement.g), 0.5);
  gl_FragColor = vec4(mix(c.rgb, complement, beat * 0.35), c.a);
}
