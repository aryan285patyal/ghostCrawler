// The ghost, over everything else, or the bead it melts into to travel.
// Params 8-11: its place, its size, the bead's radius. 12-15: how melted, whether it shows, how startled.
// 16-23: four places the bead was at a moment ago.
fn hem(x: f32, t: f32) -> f32 { return 1.16 + 0.105 * sin(x * 9.42 + t * 1.7) + 0.03 * sin(x * 4.0 - t * 1.1); }
// In units of the dome's radius: the square of how high the surface stands, below 0 outside it.
fn ghostField(p: vec2<f32>, t: f32) -> f32 {
    let up = 0.5 * (p.y - sqrt(p.y * p.y + 0.10));
    let x = p.x / (1.0 + 0.05 * smoothstep(0.2, 1.2, p.y));
    let r2 = 1.0 - x * x - up * up;
    let left = hem(x, t) - p.y;
    let e = clamp(1.0 - left / 0.2, 0.0, 1.0);
    return min(r2 * (1.0 - e * e * 0.96), left * 6.0);
}
// Height in points at pos, or below 0. The bead's tail is a string of smaller drops that flow together.
fn height(pos: vec2<f32>, t: f32) -> f32 {
    let R = P(10u); let c = vec2(P(8u), P(9u)); let melt = P(12u);
    let p = (pos - c) / R;
    let r = P(11u);
    var F = mix(ghostField(p, t) * R * R, r * r - dot(pos - c, pos - c), smoothstep(0.0, 1.0, melt));
    if (melt > 0.01) {
        let k = r * r * 0.9 + 1.0;
        let grow = smoothstep(0.55, 1.0, melt);
        for (var i = 0u; i < 4u; i++) {
            let q = vec2(P(16u + i * 2u), P(17u + i * 2u));
            let ri = r * (0.80 - 0.15 * f32(i)) * grow;
            F = smax(F, ri * ri - dot(pos - q, pos - q), k);
        }
    }
    if (F <= 0.0) { return -1.0; }
    var z = sqrt(F);
    let solid = 1.0 - melt;
    let body = clamp(F / (R * R), 0.0, 1.0);
    z += R * 0.075 * smoothstep(0.25, 1.15, p.y) * cos(p.x * 9.42 + t * 1.7) * min(body * 2.0, 1.0) * solid;
    let q = p * 1.7 + vec2(0.0, -t * 0.22);
    z += R * 0.10 * (noise(q + 1.5 * noise(q * 1.3 + t * 0.12)) - 0.5) * body;
    return max(z, 0.0);
}

@fragment
fn fs_main(in: RuneShaderIn) -> @location(0) vec4<f32> {
    let pos = in.uv * u_rune.size;
    // The ghost, or the bead it has melted into: four samples a pixel.
    var gc = vec3(0.0); var cover = 0.0;
    let melt = P(12u); let t = time(); let c0 = vec2(P(8u), P(9u)); let R = P(10u); let lamp = lampAt(); let bead = P(11u);
    var lo = c0 - vec2(R * 1.15, R * 1.1); var hi = c0 + vec2(R * 1.15, R * 1.45);
    if (melt > 0.01) { for (var i = 0u; i < 4u; i++) { let q = vec2(P(16u + i * 2u), P(17u + i * 2u)); lo = min(lo, q - bead * 1.4); hi = max(hi, q + bead * 1.4); } }
    if (any(pos < lo) || any(pos > hi) || P(13u) < 0.01) { return vec4(0.0); }
    {
        for (var k = 0; k < 4; k++) {
            let at2 = pos + (vec2(f32(k & 1), f32(k >> 1u)) - 0.5) * 0.5 / u_rune.scale;
            let z = height(at2, t);
            if (z < 0.0) { continue; }
            cover += 0.25;
            let q = max(R * 0.012, 0.6);
            let zx = max(height(at2 + vec2(q, 0.0), t), 0.0) - max(height(at2 - vec2(q, 0.0), t), 0.0);
            let zy = max(height(at2 + vec2(0.0, q), t), 0.0) - max(height(at2 - vec2(0.0, q), t), 0.0);
            let n = normalize(vec3(-zx / (2.0 * q), -zy / (2.0 * q), 1.0));
            let toLamp = normalize(lamp + vec3(0.0, 0.0, 130.0) - vec3(at2, z * 0.9));
            let p = (at2 - c0) / R;
            let look = clamp((lamp.xy - c0) / (R * 3.0), vec2(-1.0), vec2(1.0));
            let ex = abs(p.x - look.x * 0.17) - 0.32;
            let ey = p.y - look.y * 0.13 + 0.02;
            let blink = mix(blinks(t), 1.3, P(14u)) * (1.0 - smoothstep(0.0, 0.35, melt));
            let eye = select(9.0, length(vec2(ex / 0.150, ey / (0.215 * max(blink, 0.02)))), blink > 0.03);
            var c = room(reflect(vec3(0.0, 0.0, -1.0), n), toLamp, 1.0, t) * vec3(0.97, 0.98, 1.0);
            c += fire(vec3(1.0, 0.34, 0.07)) * 0.08 * max(dot(n, toLamp), 0.0) * power();
            c += vec3(0.35, 0.48, 1.0) * 0.20 * pow(1.0 - n.z, 3.0) * smoothstep(0.3, -0.6, n.x + n.y * 0.6);
            if (eye < 1.12) {
                let e2 = vec2((p.x - look.x * 0.17 - sign(p.x - look.x * 0.17) * 0.32) / 0.150, ey / (0.215 * max(blink, 0.02)));
                c = mix(c * 0.35, hollow(e2, vec2(-sign(e2.x + 0.0) * 0.0 - look.x * 0.16, -0.16 - look.y * 0.12), toLamp, t), smoothstep(1.06, 0.99, eye));
            }
            gc += c * 0.25;
        }
    }
    if (cover <= 0.0) { return vec4(0.0); }
    return finish(gc / cover, cover * P(13u), in.pos.xy);
}
