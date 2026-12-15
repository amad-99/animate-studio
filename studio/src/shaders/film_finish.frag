precision mediump float;
varying vec2 v_uv;
uniform sampler2D u_tex;
uniform float u_time;
float hash(vec2 p){ return fract(sin(dot(p, vec2(12.9898,78.233)))*43758.5453); }
vec3 aces(vec3 x){
  float a=2.51,b=0.03,c=2.43,d=0.59,e=0.14;
  return clamp((x*(a*x+b))/(x*(c*x+d)+e), 0.0, 1.0);
}
void main() {
  vec4 c = texture2D(u_tex, v_uv);
  vec3 col = aces(c.rgb * 1.05);
  float g = hash(v_uv * vec2(1280.0, 720.0) + u_time);
  col += (g - 0.5) * 0.035;
  gl_FragColor = vec4(col, c.a);
}
