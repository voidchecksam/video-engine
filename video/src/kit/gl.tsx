// Frame-exact WebGL2 layers shared by every brand: full-screen fragment shaders and GPU point sprites. Everything is a
// pure function of the frame, so renders are deterministic across Remotion's parallel tabs.
import type {CSSProperties, FC} from 'react';
import {createContext, useContext, useEffect, useLayoutEffect, useRef, useState} from 'react';
import {cancelRender, continueRender, delayRender, useCurrentFrame, useVideoConfig} from 'remotion';

export type Uniforms = Record<string, number | readonly number[]>;
export interface Attr {size: 1 | 2 | 3 | 4; data: Float32Array}

const LIB = `
float hash11(float p){p=fract(p*.1031);p*=p+33.33;p*=p+p;return fract(p);}
float hash21(vec2 p){vec3 p3=fract(vec3(p.xyx)*.1031);p3+=dot(p3,p3.yzx+33.33);return fract((p3.x+p3.y)*p3.z);}
vec2 hash22(vec2 p){vec3 p3=fract(vec3(p.xyx)*vec3(.1031,.1030,.0973));p3+=dot(p3,p3.yzx+33.33);return fract((p3.xx+p3.yz)*p3.zy);}
float noise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*f*(f*(f*6.-15.)+10.);
 return mix(mix(hash21(i),hash21(i+vec2(1,0)),f.x),mix(hash21(i+vec2(0,1)),hash21(i+vec2(1,1)),f.x),f.y);}
mat2 rot(float a){float c=cos(a),s=sin(a);return mat2(c,-s,s,c);}
float fbm(vec2 p){float a=.5,s=0.;for(int i=0;i<6;i++){s+=a*noise(p);p=rot(.62)*p*2.03+17.1;a*=.5;}return s;}
vec3 aces(vec3 x){return clamp((x*(2.51*x+.03))/(x*(2.43*x+.59)+.14),0.,1.);}
vec3 lin(vec3 c){return pow(c,vec3(2.2));}
vec3 srgb(vec3 c){return pow(max(c,0.),vec3(1./2.2));}
vec3 thinfilm(float d){return .5+.5*cos(6.28318*(vec3(1.,1.22,1.48)*d+vec3(0.,.33,.67)));}
float dither(vec2 f){return (hash21(f)-.5)/255.;}
`;

const program = (gl: WebGL2RenderingContext, vs: string, fs: string): WebGLProgram => {
  const p = gl.createProgram()!;
  for (const [type, src] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]] as const) {
    const s = gl.createShader(type)!;
    gl.shaderSource(s, `#version 300 es\nprecision highp float;\n${src}`);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(`shader: ${gl.getShaderInfoLog(s)}`);
    gl.attachShader(p, s);
  }
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(`link: ${gl.getProgramInfoLog(p)}`);
  return p;
};

const setUniforms = (gl: WebGL2RenderingContext, p: WebGLProgram, u: Uniforms): void => {
  for (const [k, v] of Object.entries(u)) {
    const loc = gl.getUniformLocation(p, k);
    if (!loc) continue;
    if (typeof v === 'number') gl.uniform1f(loc, v);
    else if (v.length === 2) gl.uniform2fv(loc, v as number[]);
    else if (v.length === 3) gl.uniform3fv(loc, v as number[]);
    else gl.uniform4fv(loc, v as number[]);
  }
};

const release = (gl: WebGL2RenderingContext | null): void => {
  gl?.getExtension('WEBGL_lose_context')?.loseContext();
};

/** The frame a scene was designed for. A Short shows 1920x1080 scenes inside a vertical video, so its layers must not
 * take their aspect from the composition. */
export const SceneSize = createContext<{width: number; height: number} | null>(null);

const fill: CSSProperties = {position: 'absolute', inset: 0, width: '100%', height: '100%', display: 'block'};
const CONTEXT = {preserveDrawingBuffer: true, premultipliedAlpha: true, alpha: true, antialias: false} as const;

const decoded = new Map<string, HTMLImageElement>();

/** Every image already decoded in this tab, or null if any is still to load. */
const fromCache = (urls: Readonly<Record<string, string>>): Record<string, HTMLImageElement> | null => {
  const got = Object.entries(urls).map(([name, url]) => [name, decoded.get(url)] as const);
  return got.every(([, im]) => im) ? (Object.fromEntries(got) as Record<string, HTMLImageElement>) : null;
};

/** Images for shader samplers, loaded once per URL; rendering waits for them. The wait is asked for in a layout effect: a passive
 * effect runs after Remotion has judged the frame ready, so a layer that appears mid-render was captured with no picture. */
const useImages = (urls: Readonly<Record<string, string>>): Record<string, HTMLImageElement> | null => {
  const [imgs, setImgs] = useState<Record<string, HTMLImageElement> | null>(() => fromCache(urls));
  const key = JSON.stringify(urls);
  useLayoutEffect(() => {
    const ready = fromCache(urls);
    if (ready) {
      setImgs(ready);
      return;
    }
    const handle = delayRender(`textures ${key}`, {timeoutInMilliseconds: 60000});
    Promise.all(Object.values(urls).map(async (url) => {
      if (decoded.has(url)) return;
      const im = new Image();
      im.crossOrigin = 'anonymous';
      im.src = url;
      await im.decode();
      decoded.set(url, im);
    })).then(() => {
      setImgs(fromCache(urls));
      requestAnimationFrame(() => requestAnimationFrame(() => continueRender(handle)));
    }).catch((e: unknown) => cancelRender(e instanceof Error ? e : new Error(String(e))));
  }, [key]);
  return imgs;
};

const NO_TEXTURES = {} as const;

/** Full-screen fragment shader. `frag` defines `vec4 image(vec2 uv, vec2 px)`: uv 0..1 y-up, px in pixels y-up. */
export const Shader: FC<{frag: string; uniforms?: Uniforms; textures?: Readonly<Record<string, string>>; scale?: number; style?: CSSProperties; width?: number; height?: number}> = ({
  frag, uniforms = {}, textures = NO_TEXTURES, scale = 1, style, width, height}) => {
  const images = useImages(textures);
  const ref = useRef<HTMLCanvasElement>(null);
  const st = useRef<{gl: WebGL2RenderingContext; p: WebGLProgram} | null>(null);
  const frame = useCurrentFrame();
  const cfg = useVideoConfig();
  const scene = useContext(SceneSize);
  const w = width ?? scene?.width ?? cfg.width, h = height ?? scene?.height ?? cfg.height;
  useLayoutEffect(() => {
    const gl = ref.current!.getContext('webgl2', CONTEXT) as WebGL2RenderingContext | null;
    if (!gl) throw new Error('no webgl2');
    const p = program(gl, 'const vec2 q[3]=vec2[3](vec2(-1,-1),vec2(3,-1),vec2(-1,3));void main(){gl_Position=vec4(q[gl_VertexID],0,1);}',
      `uniform vec2 uRes;uniform float uTime;out vec4 o;${Object.keys(textures).map((t) => `uniform sampler2D ${t};`).join('')}${LIB}${frag}
       void main(){vec2 uv=gl_FragCoord.xy/uRes;vec4 c=image(uv,gl_FragCoord.xy);c.rgb+=dither(gl_FragCoord.xy);o=vec4(c.rgb*c.a,c.a);}`);
    st.current = {gl, p};
  }, [frag]);
  useLayoutEffect(() => {
    const {gl, p} = st.current!;
    if (!images) return;
    gl.useProgram(p);
    Object.entries(images).forEach(([name, im], i) => {
      gl.activeTexture(gl.TEXTURE0 + i);
      gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
      gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, im);
      gl.generateMipmap(gl.TEXTURE_2D);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      gl.uniform1i(gl.getUniformLocation(p, name), i);
    });
  }, [images, frag]);
  useLayoutEffect(() => {
    const {gl, p} = st.current!;
    if (!images) return;                  // an unbound sampler reads as opaque black
    gl.viewport(0, 0, w * scale, h * scale);
    gl.useProgram(p);
    setUniforms(gl, p, {uRes: [w * scale, h * scale], uTime: frame / cfg.fps, ...uniforms});
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  });
  useEffect(() => () => release(st.current?.gl ?? null), []);
  return <canvas ref={ref} width={w * scale} height={h * scale} style={{...fill, ...style}} />;
};

const SPRITES = {
  // hot core plus a wide soft halo: reads as light, not as a disc
  glow: 'float r=length(q);if(r>1.)discard;float g=exp(-r*r*18.)+.22*exp(-r*r*4.)*(1.-r);c=vec4(vColor.rgb*g*vColor.a,g*vColor.a*uAlpha);',
  // a struck copper cent, spinning with vSpin
  coin: `float cs=cos(vSpin);vec2 e=vec2(q.x/max(.14,abs(cs)),q.y);float r=length(e);if(r>1.)discard;
    float rim=smoothstep(.80,.90,r);float lite=.55+.45*dot(normalize(vec3(e*.6*sign(cs),1.)),normalize(vec3(-.5,-.6,.7)));
    float glint=pow(max(0.,1.-abs(e.x*.7-e.y*.5-cs*.9)*2.2),6.);
    vec3 m=mix(vColor.rgb,vColor.rgb*.62,rim*.5)*lite+vec3(1.,.9,.75)*glint*.8+vColor.rgb*rim*.35*step(0.,-e.y-e.x);
    float a=smoothstep(1.,.93,r)*vColor.a;c=vec4(m*a,a);`,
  // a printed dot: flat ink, crisp edge
  dot: 'float r=length(q);if(r>1.)discard;float a=smoothstep(1.,.82,r)*vColor.a;c=vec4(vColor.rgb*a,a);',
  soft: 'float r=length(q);if(r>1.)discard;float a=smoothstep(1.,.0,r)*vColor.a;c=vec4(vColor.rgb*a,a);',
} as const;

/** GPU points. `vert` is the body that sets `p` (px, y-down), `size` (px diameter), `vColor` and `vSpin`. `fns` is
 * optional GLSL placed before main. */
export const Points: FC<{count: number; attrs: Record<string, Attr>; vert: string; fns?: string; uniforms?: Uniforms;
  sprite?: keyof typeof SPRITES; blend?: 'add' | 'alpha'; style?: CSSProperties; width?: number; height?: number}> = ({
  count, attrs, vert, fns = '', uniforms = {}, sprite = 'glow', blend = 'add', style, width, height}) => {
  const ref = useRef<HTMLCanvasElement>(null);
  const st = useRef<{gl: WebGL2RenderingContext; p: WebGLProgram} | null>(null);
  const frame = useCurrentFrame();
  const cfg = useVideoConfig();
  const scene = useContext(SceneSize);
  const w = width ?? scene?.width ?? cfg.width, h = height ?? scene?.height ?? cfg.height;
  const names = Object.keys(attrs).join();
  useLayoutEffect(() => {
    const gl = ref.current!.getContext('webgl2', CONTEXT) as WebGL2RenderingContext | null;
    if (!gl) throw new Error('no webgl2');
    const decl = Object.entries(attrs).map(([k, a]) => `in ${a.size === 1 ? 'float' : `vec${a.size}`} ${k};`).join('');
    const user = Object.entries(uniforms).map(([k, v]) => `uniform ${typeof v === 'number' ? 'float' : `vec${v.length}`} ${k};`).join('');
    const p = program(gl, `uniform vec2 uRes;uniform float uTime;${user}${decl}out vec4 vColor;out float vSpin;${LIB}${fns}
      void main(){vec3 p=vec3(0);float size=4.;vColor=vec4(1);vSpin=0.;${vert}
      gl_Position=vec4(p.x/uRes.x*2.-1.,1.-p.y/uRes.y*2.,0,1);gl_PointSize=size;}`,
      `uniform float uAlpha;in vec4 vColor;in float vSpin;out vec4 o;void main(){vec2 q=gl_PointCoord*2.-1.;vec4 c;${SPRITES[sprite]}o=c;}`);
    st.current = {gl, p};
  }, [vert, fns, sprite, names]);
  useLayoutEffect(() => {
    const {gl, p} = st.current!;
    gl.useProgram(p);
    for (const [k, a] of Object.entries(attrs)) {
      const loc = gl.getAttribLocation(p, k);
      if (loc < 0) continue;
      gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
      gl.bufferData(gl.ARRAY_BUFFER, a.data, gl.STATIC_DRAW);
      gl.enableVertexAttribArray(loc);
      gl.vertexAttribPointer(loc, a.size, gl.FLOAT, false, 0, 0);
    }
  }, [attrs, vert, sprite]);
  useLayoutEffect(() => {
    const {gl, p} = st.current!;
    gl.viewport(0, 0, w, h);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, blend === 'add' ? gl.ONE : gl.ONE_MINUS_SRC_ALPHA);
    gl.useProgram(p);
    setUniforms(gl, p, {uRes: [w, h], uTime: frame / cfg.fps, uAlpha: blend === 'add' ? 0 : 1, ...uniforms});
    gl.drawArrays(gl.POINTS, 0, count);
  });
  useEffect(() => () => release(st.current?.gl ?? null), []);
  return <canvas ref={ref} width={w} height={h} style={{...fill, mixBlendMode: blend === 'add' ? 'screen' : undefined, ...style}} />;
};

/** Seeded uniform floats (mulberry32): the same particles on every frame and every tab. */
export const rand = (n: number, seed: number): Float32Array => {
  const out = new Float32Array(n);
  let a = seed >>> 0;
  for (let i = 0; i < n; i++) {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    out[i] = ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  }
  return out;
};

/** `n` points spread evenly through the ink of `text` (px, centred on 0,0), for particles that converge into type. */
export const sampleText = (text: string, font: string, n: number, seed: number): Float32Array => {
  const c = document.createElement('canvas');
  const g = c.getContext('2d', {willReadFrequently: true})!;
  g.font = font;
  const m = g.measureText(text);
  const w = Math.ceil(m.width) + 8, h = Math.ceil(m.actualBoundingBoxAscent + m.actualBoundingBoxDescent) + 8;
  c.width = w;
  c.height = h;
  g.font = font;
  g.fillText(text, 4, m.actualBoundingBoxAscent + 4);
  const px = g.getImageData(0, 0, w, h).data;
  const ink: number[] = [];
  for (let i = 3, k = 0; i < px.length; i += 4, k++) if (px[i] > 128) ink.push(k);
  const r = rand(n * 3, seed);
  const out = new Float32Array(n * 2);
  for (let i = 0; i < n; i++) {
    const k = ink[Math.floor(r[i * 3] * ink.length)] ?? 0;
    out[i * 2] = (k % w) - w / 2 + r[i * 3 + 1] - 0.5;
    out[i * 2 + 1] = Math.floor(k / w) - h / 2 + r[i * 3 + 2] - 0.5;
  }
  return out;
};
