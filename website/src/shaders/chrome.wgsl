// A thing the ghost can get into: a plain dark plate, then chrome that spreads from where it went in.
// The element's own text is the lettering, which comes up white-hot behind the front and cools to silver.
// Params 8-9: where the box is on the screen. 12-15: how much of it is taken, how open its eyes are, and
// where the ghost went in. 16-19: the eyes' place across, their scale, whether the lettering shows on the
// plain plate, and the corner radius.
fn slab(p: vec2<f32>, t: f32) -> f32 {
    let size = u_rune.size; let r = P(19u);
    let q = abs(p - size * 0.5) - size * 0.5 + r;
    let d = r - length(max(q, vec2(0.0))) - min(max(q.x, q.y), 0.0);
    if (d <= 0.0) { return -1.0; }
    let deep = min(size.y * 0.42, 24.0);
    let e = clamp(1.0 - d / deep, 0.0, 1.0);
    let w = (p + vec2(P(8u), 0.0)) * 0.02 + vec2(0.0, -t * 0.2);
    return deep * sqrt(1.0 - e * e * 0.98) + 2.6 * (noise(w * 1.6 + noise(w * 2.0 + t * 0.1)) - 0.5);
}

@fragment
fn fs_main(in: RuneShaderIn) -> @location(0) vec4<f32> {
    let size = u_rune.size; let p = in.uv * size; let pos = p + vec2(P(8u), P(9u));
    let t = time(); let lamp = lampAt();
    let z = slab(p, t);
    if (z < 0.0) { return vec4(0.0); }
    let q = 0.9;
    let n = normalize(vec3(
        (max(slab(p - vec2(q, 0.0), t), 0.0) - max(slab(p + vec2(q, 0.0), t), 0.0)) / (2.0 * q),
        (max(slab(p - vec2(0.0, q), t), 0.0) - max(slab(p + vec2(0.0, q), t), 0.0)) / (2.0 * q), 1.0));
    let toLamp = vec3(lamp.xy - pos, lamp.z); let L = normalize(toLamp);
    let near = pow(lamp.z / length(toLamp), 1.6) * power();
    let label = rune_sample(in.uv).a;
    let took = P(12u); let eyes = P(13u);

    var plain = vec3(0.010, 0.014, 0.030) + fire(vec3(1.0, 0.28, 0.04)) * 0.06 * near + 0.02 * max(-n.y, 0.0);
    plain = mix(plain, vec3(0.80, 0.84, 0.95), label * P(18u));

    var chrome = room(reflect(vec3(0.0, 0.0, -1.0), n), L, 1.0, t) + vec3(0.035, 0.042, 0.070);
    chrome *= mix(1.0, 0.45, smoothstep(0.06, 0.02, abs(n.x) + abs(n.y)));
    // Where words are always on show, the middle of the plate is smoked, so that dawn can't wash them out.
    let rim2 = smoothstep(0.10, 0.45, abs(n.x) + abs(n.y));
    chrome = mix(chrome, mix(min(chrome, vec3(0.060, 0.064, 0.085)), chrome, rim2), P(18u));
    let edge = took * (length(size) * 1.03 + 8.0) - distance(p, vec2(P(14u), P(15u))) + min(14.0, size.y * 0.24) * (noise(pos * 0.06 + t) - 0.5);
    let heat = exp(-max(edge, 0.0) * 0.028) * step(took, 0.999);
    // Behind the lettering the metal is dull, so that it always reads.
    chrome = mix(chrome, min(chrome, vec3(0.10, 0.11, 0.14)), smoothstep(0.0, 0.5, max(max(label, rune_sample((p + vec2(1.5, 0.0)) / size).a), max(rune_sample((p - vec2(1.5, 0.0)) / size).a, rune_sample((p + vec2(0.0, 1.5)) / size).a))));
    chrome = mix(chrome, mix(vec3(0.90, 0.93, 1.0), vec3(2.6, 1.05, 0.28), heat), label * smoothstep(4.0, 16.0, edge));
    if (eyes > 0.03) {
        let k = P(17u);
        let look = clamp((lamp.xy - pos + p - size * 0.5) / 300.0, vec2(-1.0), vec2(1.0));
        let o = (p - vec2(P(16u), size.y * 0.5) - look * 3.0 * k) / k;
        let e = vec2((o.x - sign(o.x) * 9.0) / 5.4, o.y / (9.0 * max(eyes * blinks(t), 0.05)));
        chrome = mix(chrome, hollow(e, vec2(-look.x * 0.18, -0.2 - look.y * 0.14), L, t), smoothstep(1.1, 0.92, length(e)));
    }
    let on = step(0.001, took);
    let rim = exp(-abs(edge) * 0.16) * on * step(took, 0.995);
    return finish(mix(plain, chrome, smoothstep(-1.5, 1.5, edge) * on) + fire(vec3(1.0, 0.5, 0.2)) * rim * 0.7, clamp(z, 0.0, 1.0), in.pos.xy);
}
