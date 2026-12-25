// Solid chrome lettering. Texture 0 has two maps of the heading: how far each place is from the
// letters' edge, and under it a soft copy of the letters, whose slopes make the faces swell.
// Params 8-11: where the box is on the screen, the letters' size, how deep they are. 12-13: the screen.
// 14: how lit the letters are, from 0 to 1.
const DENSITY: f32 = 56.0;
fn polish(n: vec3<f32>, wave: f32, near: f32) -> vec3<f32> {
    let v = n.y * 1.25 + n.x * 0.35 + wave;
    let sky = mix(vec3(0.10, 0.13, 0.22), vec3(0.95, 1.02, 1.20), smoothstep(-0.05, -0.62, v));
    let floor = mix(vec3(0.006, 0.007, 0.014), fire(vec3(0.62, 0.20, 0.035)) * (0.25 + 1.3 * near), smoothstep(0.10, 0.75, v));
    var c = mix(sky, floor, smoothstep(-0.035, 0.035, v));
    // A strip light, thin and bright, that slides over the curve as the lamp moves.
    c += vec3(1.3, 1.35, 1.5) * smoothstep(0.045, 0.012, abs(v + 0.30));
    return c;
}
fn at(p: vec2<i32>) -> f32 {
    let lo = vec2<i32>(u_rune.tex[0].atlas_uv.xy); let size = vec2<i32>(u_rune.tex[0].atlas_uv.zw);
    let c = rune_linear_to_srgb(textureLoad(t_tex0, lo + clamp(p, vec2(0), size - 1), 0).rgb);
    return (round(c.r * 255.0) * 256.0 + round(c.g * 255.0)) / 65535.0;
}
fn smoothAt(p: vec2<f32>, down: i32) -> f32 {
    let half = vec2<i32>(i32(u_rune.tex[0].atlas_uv.z), i32(u_rune.tex[0].atlas_uv.w) / 2);
    let q = p - 0.5; let i = vec2<i32>(floor(q)); let f = fract(q);
    let a = clamp(i, vec2(0), half - 1) + vec2(0, down * half.y); let b = clamp(i + 1, vec2(0), half - 1) + vec2(0, down * half.y);
    return mix(mix(at(a), at(vec2(b.x, a.y)), f.x), mix(at(vec2(a.x, b.y)), at(b), f.x), f.y);
}
// How far inside the letters a place is, in ems. Below 0 outside.
fn inside(p: vec2<f32>) -> f32 { return (smoothAt(p * DENSITY, 0) - 0.5) * 2.0; }
fn swell(p: vec2<f32>) -> f32 { return smoothAt(p * DENSITY, 1); }

@fragment
fn fs_main(in: RuneShaderIn) -> @location(0) vec4<f32> {
    let em = P(10u); let screen = vec2(P(12u), P(13u));
    let local = in.uv * u_rune.size; let pos = local + vec2(P(8u), P(9u));
    let lamp = lampAt(); let t = time();
    let dist = length(vec3(lamp.xy - pos, lamp.z));
    let L = normalize(vec3(lamp.xy - pos, lamp.z * 0.9));
    let near = pow(lamp.z / dist, 1.6) * power();
    let p = local / em; let pixel = 1.0 / (em * u_rune.scale);
    let here = inside(p);
    let face = smoothstep(-0.5, 0.5, here / pixel);
    var col = vec3(0.0); var cover = 0.0;
    if (face < 0.999) {
        // Walk back along the side until a letter's outline is reached. The map says how far it is safe to go.
        let back = vec2((screen.x * 0.5 - pos.x) / screen.y, 1.15) * P(11u);
        let speed = length(back);
        var f = 0.0; var nearest = -1.0; var at0 = 0.0;
        for (var i = 0; i < 26; i++) {
            let d = inside(p - back * f);
            if (d > nearest) { nearest = d; at0 = f; }
            if (d > -pixel * 0.25 || f >= 1.0) { break; }
            f = min(f - d * 0.92 / speed, 1.0);
        }
        // The walk ends within a quarter of a pixel, and all of that is solid. Only a near miss is an edge.
        cover = smoothstep(-0.9, -0.25, nearest / pixel);
        if (cover > 0.0) {
            f = at0;
            let e = 0.022;
            var out = vec2(0.0);
            // The walk stops a little short, by a different amount for each pixel. Two more steps, straight
            // at the edge, land on it exactly, or the side would show the steps like the grain in wood.
            for (var i = 0; i < 2; i++) {
                let q = p - back * f;
                out = normalize(-vec2(swell(q + vec2(e, 0.0)) - swell(q - vec2(e, 0.0)), swell(q + vec2(0.0, e)) - swell(q - vec2(0.0, e))) + 1e-5);
                f = clamp(f - inside(q) / max(dot(out, back), speed * 0.12), 0.0, 1.0);
            }
            // Rolled from front to back, so that reflections run along the side.
            let n = normalize(vec3(out, 0.62 - 0.52 * f));
            var w = room(reflect(vec3(0.0, 0.0, -1.0), n), L, 0.85, t);
            let v = out.y * 0.30 + out.x * 0.5 + (f - 0.42) * 0.8 + (pos.x - lamp.x) / screen.x * 0.5;
            w += vec3(0.42, 0.48, 0.66) * exp(-pow(v * 4.2, 2.0)) + vec3(1.2, 1.25, 1.4) * exp(-pow((v + 0.05) * 17.0, 2.0)) * 0.8;
            w += fire(vec3(1.0, 0.34, 0.06)) * near * (0.16 + 2.4 * pow(max(dot(n, normalize(L + vec3(0.0, 0.0, 0.5))), 0.0), 9.0));
            col = (w + vec3(0.010, 0.013, 0.024)) * mix(1.0, 0.16, f);
        }
    }
    if (face > 0.001) {
        let e = 0.012;
        let g = vec2(swell(p + vec2(e, 0.0)) - swell(p - vec2(e, 0.0)), swell(p + vec2(0.0, e)) - swell(p - vec2(0.0, e))) / (2.0 * e);
        let k = pos * 92.0 / em;
        let bow = vec2(0.18 * sin(k.x * 0.0085 + t * 0.21), 0.13 * sin(k.x * 0.005 - t * 0.17) - 0.08) + 0.28 * (vec2(noise(k * 0.022 + t * 0.09), noise(k * 0.022 + 9.0 - t * 0.08)) - 0.5);
        let n = normalize(vec3(-g * 0.115 + bow, 1.0));
        var m = room(reflect(vec3(0.0, 0.0, -1.0), n), L, 1.0, t);
        let slide = 0.10 * sin(k.x * 0.011 + t * 0.25) + clamp((lamp.y - pos.y) / screen.y, -0.6, 0.6) * 0.22 - 0.06;
        m += polish(n, slide, near) * 0.62 + fire(vec3(1.0, 0.36, 0.08)) * 0.05 * near;
        // Even in the darkest reflection a letter stays light enough to read.
        m = max(m, vec3(0.055, 0.062, 0.090));
        col = mix(col, m, face / max(face + cover * (1.0 - face), 1e-4));
        cover = face + cover * (1.0 - face);
    }
    if (cover <= 0.0) { return vec4(0.0); }
    return finish(col * P(14u), cover, in.pos.xy);
}
