// Shared by every metal thing: the light, and the room that metal mirrors.
// Params 0-3: the lamp's x, y and height over the desk in points, and how bright it burns.
// Params 4-7: time, how far the room has turned, how far dawn has come, how cold the light is.
fn P(i: u32) -> f32 { return rune_param(i); }
fn lampAt() -> vec3<f32> { return vec3(P(0u), P(1u), P(2u)); }
fn power() -> f32 { return P(3u); }
fn time() -> f32 { return P(4u); }
fn dawn() -> f32 { return P(6u); }
fn fire(warm: vec3<f32>) -> vec3<f32> { return mix(warm, vec3(0.42, 0.62, 1.0) * dot(warm, vec3(0.5)), P(7u)); }
fn hash(p: vec2<f32>) -> f32 { return fract(sin(dot(p, vec2<f32>(127.1, 311.7))) * 43758.5453); }
fn noise(p: vec2<f32>) -> f32 {
    let i = floor(p); let f = fract(p); let u = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), u.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), u.x), u.y);
}
fn smax(a: f32, b: f32, k: f32) -> f32 { let h = max(k - abs(a - b), 0.0) / k; return max(a, b) + h * h * k * 0.25; }
// What a polished surface sees in direction r: a dark room, a cool window, the lamp, and later the dawn.
fn room(r: vec3<f32>, toLamp: vec3<f32>, tight: f32, t: f32) -> vec3<f32> {
    var c = mix(vec3(0.004, 0.006, 0.015), vec3(0.030, 0.042, 0.095), smoothstep(0.45, -0.85, r.y));
    // The lit desk, seen from below and at the rims.
    let flat = normalize(vec2(toLamp.x, toLamp.y) + 1e-4);
    c += fire(vec3(0.30, 0.085, 0.014)) * smoothstep(0.35, -0.7, r.z) * (0.03 + 1.5 * pow(max(dot(normalize(r.xy + 1e-4), flat), 0.0), 2.0)) * power();
    // A thin cool rim everywhere else, so edges read as silver.
    c += vec3(0.055, 0.070, 0.105) * smoothstep(0.1, -0.8, r.z);
    // Horizon line, which is what makes metal look like metal.
    c *= mix(1.0, 0.18, smoothstep(0.30, 0.0, abs(r.y - 0.16)));
    let a = P(5u);
    let w = normalize(vec3(-0.75 * cos(a), -0.45 - 0.35 * sin(a), 0.42));
    let side = normalize(cross(w, vec3(0.0, 1.0, 0.0))); let top = cross(side, w);
    let q = vec2(dot(r, side), dot(r, top));
    let soft = 0.02 + 0.22 * (1.0 - tight);
    let pane = smoothstep(0.34 + soft, 0.34 - soft, abs(q.x)) * smoothstep(0.52 + soft, 0.52 - soft, abs(q.y)) * step(0.0, dot(r, w));
    let bars = mix(1.0, smoothstep(0.012, 0.03 + soft * 0.4, abs(q.x)) * smoothstep(0.012, 0.03 + soft * 0.4, abs(q.y - 0.06)), tight);
    c += vec3(0.42, 0.56, 1.0) * 0.85 * pane * bars;
    // Dawn: a warm line along the bottom of the room, and pale sky above it.
    c += dawn() * (vec3(0.62, 0.27, 0.13) * exp(-pow((r.y - 0.12) * 3.2, 2.0)) + vec3(0.10, 0.16, 0.34) * smoothstep(0.2, -0.9, r.y));
    let d = max(dot(r, toLamp), 0.0);
    c += fire(vec3(1.0, 0.30, 0.045)) * (17.0 * pow(d, mix(50.0, 700.0, tight)) + 1.5 * pow(d, 14.0) + 0.22 * pow(d, 3.0)) * power();
    return c;
}
// A hole cut in a shell: the cut's own thickness, then the dark inside with firelight on its far wall.
// `e` is where we are in the hole, 1 at its rim; `lean` is which way we see into it.
fn hollow(e: vec2<f32>, lean: vec2<f32>, toLamp: vec3<f32>, t: f32) -> vec3<f32> {
    let inner = length(e + lean);
    let wall = smoothstep(0.80, 0.90, inner);
    let out = normalize(e + 1e-4);
    // The cut edge faces inwards.
    let cut = room(reflect(vec3(0.0, 0.0, -1.0), normalize(vec3(-out * 1.3, 0.55))), toLamp, 0.7, t) * 0.55 + vec3(0.012, 0.015, 0.024);
    // The far wall curves the other way, so the light lands on the side away from the lamp.
    let far = normalize(vec3((e + lean) * 0.85, 0.7));
    let lit = pow(max(dot(normalize(vec3(-toLamp.xy, 0.55)), vec3(far.xy * -1.0, far.z)), 0.0), 3.0);
    let depth = vec3(0.0006, 0.0008, 0.002) + fire(vec3(1.0, 0.24, 0.03)) * 0.045 * lit * smoothstep(1.0, 0.2, inner) * power();
    return mix(depth, cut, wall);
}
fn shade(c: vec3<f32>) -> vec3<f32> { let x = c * 1.15; return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), vec3(0.0), vec3(1.0)); }
fn blinks(t: f32) -> f32 { return mix(1.0, 0.1, smoothstep(0.975, 0.985, sin(t * 1.35 + 1.0))); }
fn finish(c: vec3<f32>, a: f32, at: vec2<f32>) -> vec4<f32> { return rune_from_srgb(vec4(rune_linear_to_srgb(shade(c)) + (hash(at) - 0.5) / 255.0, a)); }
