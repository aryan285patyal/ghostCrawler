// The desk behind the whole page: dark felt, a pool of firelight, and the ghost's shadow in it.
// Params 8-11: the ghost's place, its size, and how melted it is.
@fragment
fn fs_main(in: RuneShaderIn) -> @location(0) vec4<f32> {
    let pos = in.uv * u_rune.size;
    let lamp = lampAt();
    let dist = length(vec3(lamp.xy - pos, lamp.z));
    let pool = (0.75 * pow(lamp.z / dist, 5.0) + 0.55 * pow(lamp.z / dist, 16.0)) * power();
    let c = vec2(P(8u), P(9u)); let R = P(10u);
    let sp = (pos - c - (c - lamp.xy) * 0.20 - vec2(0.0, R * 0.22)) / (R * 1.08);
    let sd = max(length(vec2(sp.x, min(sp.y, 0.0))) - 1.0, sp.y - 1.16);
    let shadow = 1.0 - 0.80 * smoothstep(0.34, -0.34, sd) * (1.0 - P(11u) * 0.85);
    let grain = 0.88 + 0.24 * noise(pos * 1.3) * noise(pos * 0.31);
    var col = vec3(0.0016, 0.0024, 0.0065) * (0.75 + 0.5 * (1.0 - in.uv.y));
    col += fire(vec3(1.0, 0.27, 0.035)) * 0.21 * pool * shadow * grain * (1.0 - 0.6 * dawn());
    col += vec3(0.25, 0.36, 0.9) * 0.004 * smoothstep(1.1, 0.0, length(in.uv - vec2(0.1, 0.0)));
    // Dawn stays dark enough for pale text: no more than a tenth of white.
    let up = 1.0 - in.uv.y;
    col += dawn() * (vec3(0.004, 0.012, 0.045) + vec3(0.115, 0.040, 0.016) * exp(-up * 3.6) + vec3(0.030, 0.012, 0.030) * exp(-up * 1.5));
    return finish(col, 1.0, in.pos.xy);
}
