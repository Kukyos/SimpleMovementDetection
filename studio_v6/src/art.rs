//! The animated picture beside each setting, drawn as a tiny detector screen: faint grid, HUD
//! corner-bracket boxes with a soft glow, the user's own box colours, and the live setting value.

use std::f32::consts::{PI, TAU};

use rune::{Color, El, LineCap, Shape, TextStyle, canvas, el, row, text};

pub const W: f32 = 400.0;
pub const H: f32 = 116.0;

#[derive(Clone, Copy)]
pub struct Pal { pub ink: Color, pub muted: Color, pub line: Color, pub accent: Color, pub go: Color, pub stop: Color, pub idle: Color, pub sunk: Color }

/// What a picture reads: live setting values by key, and seconds since start.
pub trait Get { fn f(&self, key: &str) -> f32; fn b(&self, key: &str) -> bool; fn s(&self, key: &str) -> String; }

struct Label { x: f32, y: f32, s: String, c: Color, size: f32, right: bool }

struct Art { sh: Shape, labels: Vec<Label> }

impl Art {
    fn new(p: &Pal) -> Art {
        let mut a = Art { sh: Shape::new(), labels: Vec::new() };
        for i in 1..(W / 20.0) as i32 { // grid
            let x = i as f32 * 20.0;
            a.line([x, 0.0], [x, H], 1.0, p.line.alpha(0.22));
        }
        for i in 1..(H / 20.0) as i32 + 1 {
            let y = i as f32 * 20.0;
            a.line([0.0, y], [W, y], 1.0, p.line.alpha(0.22));
        }
        a
    }
    fn op(&mut self, f: impl FnOnce(Shape) -> Shape) { self.sh = f(std::mem::take(&mut self.sh)); }
    fn line(&mut self, a: [f32; 2], b: [f32; 2], w: f32, c: Color) { self.op(|s| s.line(a, b, w, LineCap::Round, c)); }
    fn poly(&mut self, pts: Vec<[f32; 2]>, w: f32, c: Color) { self.op(|s| s.stroke(pts, w, c)); }
    fn fill(&mut self, pts: Vec<[f32; 2]>, c: Color) { self.op(|s| s.fill(pts, c)); }
    fn rect(&mut self, [x, y, w, h]: [f32; 4], c: Color) { self.op(|s| s.rect([x, y, w.max(0.0), h.max(0.0)], c)); }
    fn rrect(&mut self, r: [f32; 4], rad: f32, c: Color) { self.op(|s| s.rounded_rect(r, rad, c)); }
    fn frame(&mut self, [x, y, w, h]: [f32; 4], wid: f32, c: Color) {
        self.poly(vec![[x, y], [x + w, y], [x + w, y + h], [x, y + h], [x, y]], wid, c);
    }
    fn dashed(&mut self, [x, y, w, h]: [f32; 4], wid: f32, c: Color) {
        let edges = [([x, y], [x + w, y]), ([x + w, y], [x + w, y + h]), ([x + w, y + h], [x, y + h]), ([x, y + h], [x, y])];
        for (a, b) in edges {
            let len = ((b[0] - a[0]).hypot(b[1] - a[1])).max(1.0);
            let n = (len / 8.0).floor() as i32;
            for i in (0..n).step_by(2) {
                let (t0, t1) = (i as f32 / n as f32, ((i + 1) as f32 / n as f32).min(1.0));
                self.line(lerp2(a, b, t0), lerp2(a, b, t1), wid, c);
            }
        }
    }
    /// Detection box: soft fill, glow, and bright corner brackets.
    fn hud(&mut self, [x, y, w, h]: [f32; 4], c: Color) {
        self.rect([x, y, w, h], c.alpha(0.10));
        self.frame([x, y, w, h], 5.0, c.alpha(0.12));
        self.frame([x, y, w, h], 1.0, c.alpha(0.55));
        let k = (w.min(h) * 0.28).clamp(5.0, 14.0);
        for (cx, cy, dx, dy) in [(x, y, 1.0, 1.0), (x + w, y, -1.0, 1.0), (x, y + h, 1.0, -1.0), (x + w, y + h, -1.0, -1.0)] {
            self.poly(vec![[cx + dx * k, cy], [cx, cy], [cx, cy + dy * k]], 2.4, c);
        }
    }
    fn tag(&mut self, x: f32, y: f32, s: &str, c: Color) { // label chip above a box
        let w = 7.4 * s.chars().count() as f32 + 10.0; // bold caps at 10.5 px
        self.rrect([x, y - 16.0, w, 15.0], 3.0, c);
        self.labels.push(Label { x: x + 5.0, y: y - 15.5, s: s.into(), c: Color::srgb(0x12121a), size: 10.5, right: false });
    }
    fn circle(&mut self, cx: f32, cy: f32, r: f32, wid: f32, c: Color) {
        self.poly((0..=28).map(|i| { let a = i as f32 / 28.0 * TAU; [cx + r * a.cos(), cy + r * a.sin()] }).collect(), wid, c);
    }
    fn disc(&mut self, cx: f32, cy: f32, r: f32, c: Color) {
        self.fill((0..28).map(|i| { let a = i as f32 / 28.0 * TAU; [cx + r * a.cos(), cy + r * a.sin()] }).collect(), c);
    }
    fn txt(&mut self, x: f32, y: f32, s: impl Into<String>, c: Color, size: f32) { self.labels.push(Label { x, y, s: s.into(), c, size, right: false }); }
    fn txt_r(&mut self, x: f32, y: f32, s: impl Into<String>, c: Color, size: f32) { self.labels.push(Label { x, y, s: s.into(), c, size, right: true }); }

    /// Stick person, feet at (x, y); arm 0 = down .. 1 = straight up.
    fn person(&mut self, x: f32, y: f32, h: f32, c: Color, arm: f32, step: f32) {
        let head = h * 0.16;
        let (neck, hip) = (y - h + head, y - h * 0.45);
        let w = (2.2 * h / 60.0).max(1.4);
        self.circle(x, y - h + head / 2.0, head / 2.0, w, c);
        self.line([x, neck], [x, hip], w, c);
        let sw = (step * TAU).sin() * 0.12 * h;
        self.line([x, hip], [x - h * 0.12 + sw, y], w, c);
        self.line([x, hip], [x + h * 0.12 - sw, y], w, c);
        self.line([x, neck + 3.0], [x - h * 0.16 - sw * 0.5, neck + h * 0.28], w, c);
        let a = (-60.0 + 210.0 * arm).to_radians() * 0.9 + 30f32.to_radians();
        let l = h * 0.34;
        self.line([x, neck + 3.0], [x + l * a.sin() * 0.9, neck + 3.0 + l * a.cos()], w, c);
    }

    fn bicycle(&mut self, x: f32, y: f32, r: f32, c: Color, spin: f32) {
        for cx in [x, x + 3.2 * r] {
            self.circle(cx, y, r, 2.0, c);
            for k in 0..3 { // spokes
                let a = spin + k as f32 * PI / 3.0;
                self.line([cx - r * a.cos(), y - r * a.sin()], [cx + r * a.cos(), y + r * a.sin()], 0.8, c.alpha(0.6));
            }
        }
        let p = |dx: f32, dy: f32| [x + dx * r, y + dy * r];
        self.poly(vec![p(0.0, 0.0), p(1.4, -1.2), p(2.7, -1.2), p(3.2, 0.0), p(1.5, 0.0), p(1.4, -1.2), p(1.3, -1.5)], 2.0, c);
        self.line(p(2.7, -1.2), p(2.6, -1.6), 2.0, c);
    }

    fn el(self, p: &Pal) -> El {
        let mut out = el().size(W, H).radius(10.0).fill(p.sunk).clip_rounded(10.0).border(1.0, p.line.alpha(0.6))
            .child(canvas(self.sh).size(W, H).absolute(0.0, 0.0));
        for l in self.labels {
            let t = text(l.s).font(TextStyle::new(l.size, 600.0)).color(l.c);
            out = out.child(if l.right {
                row().absolute(0.0, l.y).w(l.x).child(el().grow(1.0)).child(t)
            } else {
                t.absolute(l.x, l.y)
            });
        }
        out
    }
}

fn lerp2(a: [f32; 2], b: [f32; 2], t: f32) -> [f32; 2] { [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t] }
fn wave(t: f32, period: f32) -> f32 { 0.5 - 0.5 * (TAU * (t % period) / period).cos() }
fn pct(x: f32) -> String { format!("{:.0}%", x * 100.0) }

/// The picture for a setting, or None if it has none.
pub fn picture(key: &str, g: &dyn Get, p: &Pal, t: f32) -> Option<El> {
    let mut a = Art::new(p);
    match key {
        "show" => {
            // a tree that never moves, and a person walking across
            let (tx, ty) = (W - 70.0, 24.0);
            a.line([tx + 22.0, 96.0], [tx + 22.0, 64.0], 4.0, p.muted);
            a.disc(tx + 22.0, 50.0, 20.0, p.muted.alpha(0.45));
            if g.s("show") == "everything" {
                a.hud([tx, ty, 44.0, 74.0], p.idle);
                a.tag(tx, ty, "TREE", p.idle);
            } else {
                a.dashed([tx, ty, 44.0, 74.0], 1.0, p.idle.alpha(0.6));
                a.txt_r(W - 12.0, 100.0, "hidden until it moves", p.idle, 10.5);
            }
            let x = 36.0 + wave(t, 6.0) * (W - 190.0);
            a.person(x + 16.0, 96.0, 62.0, p.go, 0.0, t * 1.4);
            a.hud([x - 4.0, 28.0, 40.0, 72.0], p.go);
            a.tag(x - 4.0, 28.0, "MOVING", p.go);
        }
        "group_parts" => {
            let x = 30.0 + wave(t, 7.0) * (W - 200.0);
            a.bicycle(x + 20.0, 80.0, 18.0, p.go, -t * 6.0);
            a.hud([x, 42.0, 100.0, 60.0], p.go);
            if g.b("group_parts") {
                a.tag(x, 42.0, "BICYCLE +2", p.go);
                a.txt_r(W - 12.0, 96.0, "one thing", p.muted, 11.0);
            } else {
                a.hud([x + 2.0, 61.0, 36.0, 38.0], p.go);
                a.hud([x + 60.0, 61.0, 36.0, 38.0], p.go);
                a.tag(x, 42.0, "BICYCLE", p.go);
                a.txt_r(W - 12.0, 96.0, "three things", p.muted, 11.0);
            }
        }
        "part_overlap" => {
            let need = g.f("part_overlap");
            let (px, py, pw, ph) = (34.0, 26.0, 160.0, 74.0);
            let inside = 1.0 - wave(t, 5.0) * 0.75;
            let bw = 54.0;
            let bx = px + pw - bw * inside;
            let joined = inside >= need;
            a.hud([px, py, pw, ph], p.go);
            a.tag(px, py, "BICYCLE", p.go);
            // the overlap that counts, shaded
            a.rect([bx, 50.0, (px + pw - bx).min(bw), 36.0], p.accent.alpha(0.25));
            if joined { a.dashed([bx, 50.0, bw, 36.0], 1.4, p.go) } else { a.hud([bx, 50.0, bw, 36.0], p.idle) }
            a.txt_r(W - 14.0, 22.0, format!("{} inside", pct(inside)), p.ink, 15.0);
            a.txt_r(W - 14.0, 48.0, if joined { "part of the bicycle" } else { "its own thing" }, if joined { p.go } else { p.idle }, 11.0);
            a.txt_r(W - 14.0, 70.0, format!("needs {}", pct(need)), p.accent, 11.0);
            meter(&mut a, W - 120.0, 94.0, 106.0, inside, need, p);
        }
        "depth_tolerance" => {
            let (on, tol) = (g.b("depth_check"), g.f("depth_tolerance"));
            a.hud([18.0, 20.0, 130.0, 80.0], p.idle);
            a.tag(18.0, 20.0, "BUILDING", p.idle);
            let pd = 0.35 + wave(t, 6.0) * 0.55;
            let cw = 40.0 + 46.0 * (pd - 0.3);
            let merged = !on || (pd - 0.3).abs() <= tol;
            a.hud([84.0 - cw / 2.0, 98.0 - cw * 0.5, cw, cw * 0.5], if merged { p.stop } else { p.go });
            // side view: distance from the camera
            let (rx, rw) = (178.0, W - 196.0);
            a.line([rx, 78.0], [rx + rw, 78.0], 2.0, p.line);
            a.txt(rx, 86.0, "far", p.muted, 10.0);
            a.txt_r(rx + rw, 86.0, "near", p.muted, 10.0);
            let bus = rx + 0.3 * rw;
            if on { a.rrect([bus - tol * rw, 66.0, 2.0 * tol * rw, 24.0], 6.0, p.accent.alpha(0.28)); }
            a.rect([bus - 3.0, 60.0, 6.0, 36.0], p.idle);
            a.disc(rx + pd.min(1.0) * rw, 78.0, 6.0, p.ink);
            a.disc(rx + pd.min(1.0) * rw, 78.0, 11.0, p.ink.alpha(0.15));
            a.txt(rx, 18.0, if on { "same depth = same thing" } else { "depth ignored" }, p.muted, 10.5);
            a.txt(rx, 36.0, if merged { "car swallowed by the building" } else { "car is its own thing" }, if merged { p.stop } else { p.go }, 11.0);
        }
        "depth_meter" => {
            let on = g.b("depth_meter");
            for (x, y, bw, bh, d, name) in [(36.0, 18.0, 72.0, 88.0, 0.85, "NEAR"), (190.0, 54.0, 30.0, 38.0, 0.25, "FAR")] {
                a.hud([x, y, bw, bh], p.idle);
                a.tag(x, y, name, p.idle);
                if on {
                    let dd = d + 0.04 * (t * 2.0).sin();
                    a.rrect([x + bw + 5.0, y, 6.0, bh], 3.0, p.line);
                    a.rrect([x + bw + 5.0, y + bh * (1.0 - dd), 6.0, bh * dd], 3.0, p.accent);
                }
            }
            a.txt_r(W - 12.0, 96.0, if on { "bar full = close to the camera" } else { "meter off" }, p.muted, 10.5);
        }
        "move_ratio" => {
            let need = g.f("move_ratio");
            let (bh, bw, cx, y) = (70.0, 38.0, W / 2.0 - 19.0, 24.0);
            let shift = (TAU * t / 4.0).sin() * 0.22;
            let moved = shift.abs() > need;
            a.rect([cx - need * bh, 10.0, 2.0 * need * bh + bw, 100.0], p.accent.alpha(0.10));
            for sign in [-1.0, 1.0] {
                let xx = cx + sign * need * bh;
                a.line([xx, 10.0], [xx, 108.0], 1.0, p.accent.alpha(0.7));
                a.line([xx + bw, 10.0], [xx + bw, 108.0], 1.0, p.accent.alpha(0.7));
            }
            a.dashed([cx, y, bw, bh], 1.0, p.muted);
            let c = if moved { p.go } else { p.idle };
            a.hud([cx + shift * bh, y, bw, bh], c);
            a.txt(14.0, 22.0, format!("shifted {}", pct(shift.abs())), p.ink, 13.0);
            a.txt(14.0, 42.0, "of its own height", p.muted, 10.5);
            a.txt_r(W - 14.0, 22.0, if moved { "MOVING" } else { "not enough" }, c, 13.0);
            a.txt_r(W - 14.0, 42.0, format!("needs {}", pct(need)), p.accent, 10.5);
        }
        "shape_change" => {
            let need = g.f("shape_change");
            let arm = wave(t, 4.0);
            let added = arm * 0.8;
            let moved = added > need;
            let x = W / 2.0;
            a.dashed([x - 28.0, 24.0, 56.0, 82.0], 1.0, p.muted);
            if arm > 0.05 { // swept area of the arm
                let (cx, cy, r) = (x, 47.0, 30.0);
                let a0 = 60f32.to_radians();
                let a1 = a0 - 210f32.to_radians() * arm * 0.9;
                let mut pts = vec![[cx, cy]];
                pts.extend((0..=16).map(|i| { let a = a0 + (a1 - a0) * i as f32 / 16.0; [cx + r * a.sin(), cy + r * a.cos()] }));
                a.fill(pts, p.accent.alpha(0.3));
            }
            let c = if moved { p.go } else { p.idle };
            a.person(x, 104.0, 78.0, c, arm, 0.0);
            a.txt(14.0, 22.0, format!("new body area {}", pct(added)), p.ink, 13.0);
            a.txt(14.0, 42.0, "box hasn't moved", p.muted, 10.5);
            a.txt_r(W - 14.0, 22.0, if moved { "MOVING" } else { "not enough" }, c, 13.0);
            a.txt_r(W - 14.0, 42.0, format!("needs {}", pct(need)), p.accent, 10.5);
        }
        "confirm" => {
            let need = g.f("confirm").round() as usize;
            let pat = [0, 1, 0, 0, 1, 1, 1, 0, 0, 1, 1, 0];
            let n = pat.len();
            let cw = (W - 28.0) / n as f32;
            let head = (t * 3.0) as usize % (n + 4);
            for i in 0..n {
                let (mut lo, mut hi) = (i, i);
                while pat[i] == 1 && lo > 0 && pat[lo - 1] == 1 { lo -= 1 }
                while pat[i] == 1 && hi + 1 < n && pat[hi + 1] == 1 { hi += 1 }
                let ok = pat[i] == 1 && hi - lo + 1 >= need;
                let c = if i >= head { p.line.alpha(0.5) } else if ok { p.go } else if pat[i] == 1 { p.stop.alpha(0.6) } else { p.line };
                a.rrect([14.0 + i as f32 * cw + 2.0, 32.0, cw - 4.0, 40.0], 4.0, c);
            }
            let hx = 14.0 + head.min(n) as f32 * cw;
            a.line([hx, 24.0], [hx, 80.0], 2.0, p.accent);
            a.txt(14.0, 8.0, "frames: green = real move, red = glitch ignored", p.muted, 10.0);
            a.txt(14.0, 88.0, format!("a change must last {need} frame{} in a row", if need > 1 { "s" } else { "" }), p.ink, 11.0);
        }
        "still_seconds" => {
            let hold = g.f("still_seconds");
            let (span, x0, x1) = (4.0, 14.0, W - 14.0);
            let sx = |sec: f32| x0 + (x1 - x0) * sec / span;
            let stop_at = 1.2;
            let mut pts: Vec<[f32; 2]> = (0..=60).map(|i| { let sec = stop_at * i as f32 / 60.0; [sx(sec), 44.0 - 12.0 * (sec * 12.0).sin() * (1.0 - i as f32 / 60.0)] }).collect();
            pts.push([sx(span), 44.0]);
            a.poly(pts, 2.0, p.ink);
            a.txt(x0, 12.0, "moving", p.muted, 10.0);
            a.txt(sx(stop_at) + 4.0, 12.0, "stops", p.muted, 10.0);
            let red = (stop_at + hold).min(span);
            a.rrect([sx(0.0), 70.0, sx(red) - sx(0.0), 12.0], 6.0, p.go);
            a.rrect([sx(red), 70.0, sx(span) - sx(red), 12.0], 6.0, p.stop);
            let head = sx(t % span);
            a.line([head, 62.0], [head, 90.0], 2.0, p.accent);
            a.txt(x0, 94.0, format!("stays green {hold:.1} s after the last move, then red"), p.ink, 11.0);
        }
        "entering" => {
            let (on, edge) = (g.b("entering"), g.f("edge"));
            let (fx, fy, fw, fh) = (14.0, 12.0, W - 28.0, 92.0);
            a.frame([fx, fy, fw, fh], 1.0, p.line);
            a.rect([fx, fy, (edge * fw * 4.0).max(3.0), fh], p.accent.alpha(0.25)); // drawn 4x wide to be visible
            let k = (t % 5.0) / 5.0;
            let cx = fx - 60.0 + k * fw * 0.6;
            let green = on || k > 0.55;
            let c = if green { p.go } else { p.idle };
            let left = cx.max(fx);
            if cx + 60.0 > fx { a.hud([left, 56.0, cx + 60.0 - left, 34.0], c); }
            if cx + 60.0 > fx + 20.0 { a.tag(left, 56.0, if green { "ARRIVED: MOVING" } else { "WAITING" }, c); }
            a.dashed([fx + fw - 80.0, 34.0, 44.0, 44.0], 1.0, p.idle);
            a.txt(fx + fw - 84.0, 18.0, "was already here", p.idle, 10.0);
        }
        "camera_fix" => {
            let on = g.b("camera_fix");
            let (jx, jy) = (6.0 * (t * 9.0).sin(), 4.0 * (t * 7.0 + 1.0).sin());
            let x = W * 0.2 + jx;
            a.line([x, 100.0 + jy], [x, 28.0 + jy], 3.0, p.muted);
            a.line([x, 28.0 + jy], [x + 24.0, 28.0 + jy], 3.0, p.muted);
            a.disc(x + 24.0, 32.0 + jy, 4.0, p.accent);
            let alarm = !on && jx.abs() > 3.0;
            a.hud([x - 14.0, 18.0 + jy, 46.0, 86.0], if alarm { p.stop } else { p.idle });
            a.txt_r(W - 14.0, 30.0, "the camera is shaking", p.muted, 10.5);
            a.txt_r(W - 14.0, 52.0, if on { "shake removed: the post stays still" } else { "the lamp post looks like it moves" }, if on { p.idle } else { p.stop }, 11.0);
        }
        "conf" => {
            let need = g.f("conf");
            let scores = [0.92, 0.71, 0.48, 0.31, 0.14];
            let cw = (W - 28.0) / scores.len() as f32;
            for (i, sc) in scores.iter().enumerate() {
                let x = 14.0 + i as f32 * cw + 10.0;
                let keep = *sc >= need;
                let fade = 0.25 + 0.75 * sc;
                a.person(x + (cw - 20.0) / 2.0, 82.0, 52.0, p.muted.alpha(fade), 0.0, 0.0);
                if keep { a.hud([x, 26.0, cw - 20.0, 60.0], p.go) } else { a.dashed([x, 26.0, cw - 20.0, 60.0], 1.0, p.line) }
                a.rrect([x, 94.0, cw - 20.0, 4.0], 2.0, p.line);
                a.rrect([x, 94.0, (cw - 20.0) * sc, 4.0], 2.0, if keep { p.go } else { p.muted });
                a.txt(x, 100.0, pct(*sc), if keep { p.ink } else { p.muted }, 10.0);
            }
            let nx = 14.0 + 10.0;
            a.txt(nx, 6.0, format!("below {} sure is ignored", pct(need)), p.muted, 10.5);
        }
        "imgsz" => {
            let size = match g.f("imgsz") as i32 { 0 => 1920, s => s };
            let cutoff = match size { 960 => 26.0, 1280 => 18.0, _ => 10.0 };
            for (i, hh) in [60.0, 44.0, 32.0, 24.0, 17.0, 12.0, 9.0].iter().enumerate() {
                let x = 30.0 + i as f32 * (W - 60.0) / 7.0;
                let bob = (t * 2.0 + i as f32).sin() * 1.5;
                a.person(x + 10.0, 100.0 + bob, *hh, p.idle, 0.0, t + i as f32 * 0.3);
                if *hh >= cutoff { a.hud([x + 10.0 - hh * 0.32, 98.0 - hh + bob, hh * 0.64, hh + 4.0], p.go) }
            }
            a.txt(14.0, 6.0, format!("at {size}: smaller, farther people get found (slower)"), p.muted, 10.5);
        }
        _ => return None,
    }
    Some(a.el(p))
}

/// Progress bar with a threshold tick.
fn meter(a: &mut Art, x: f32, y: f32, w: f32, v: f32, need: f32, p: &Pal) {
    a.rrect([x, y, w, 6.0], 3.0, p.line);
    a.rrect([x, y, w * v.clamp(0.0, 1.0), 6.0], 3.0, if v >= need { p.go } else { p.idle });
    a.line([x + w * need, y - 4.0], [x + w * need, y + 10.0], 2.0, p.accent);
}

/// Theme card preview: the theme's own window with a tiny scene and its lamps.
pub fn theme_preview(c: &[&str; 12], hex: fn(&str) -> Color) -> El {
    let (bg, video, go, stop, idle, line) = (hex(c[0]), hex(c[11]), hex(c[7]), hex(c[8]), hex(c[9]), hex(c[3]));
    let mut a = Art { sh: Shape::new(), labels: Vec::new() };
    a.rrect([0.0, 0.0, 74.0, 46.0], 6.0, bg);
    a.rrect([5.0, 5.0, 64.0, 36.0], 4.0, video);
    a.hud([10.0, 12.0, 18.0, 24.0], go);
    a.hud([34.0, 18.0, 14.0, 18.0], stop);
    a.hud([52.0, 22.0, 12.0, 14.0], idle);
    a.frame([0.5, 0.5, 73.0, 45.0], 1.0, line);
    canvas(a.sh).size(74.0, 46.0)
}

#[cfg(test)]
mod tests {
    use super::*;
    struct G;
    impl Get for G {
        fn f(&self, _: &str) -> f32 { 0.5 }
        fn b(&self, _: &str) -> bool { true }
        fn s(&self, _: &str) -> String { "everything".into() }
    }
    #[test]
    fn every_picture_draws() {
        let c = Color::srgb(0x808080);
        let p = Pal { ink: c, muted: c, line: c, accent: c, go: c, stop: c, idle: c, sunk: c };
        for key in ["show", "group_parts", "part_overlap", "depth_tolerance", "depth_meter", "move_ratio", "shape_change",
                    "confirm", "still_seconds", "entering", "camera_fix", "conf", "imgsz"] {
            for t in [0.0, 1.3, 2.7, 4.9] {
                assert!(picture(key, &G, &p, t).is_some(), "{key}");
            }
        }
        assert!(picture("labels", &G, &p, 0.0).is_none());
    }
}
