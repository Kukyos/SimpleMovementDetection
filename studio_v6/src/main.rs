//! Motion Studio v6: the Motion Studio window rebuilt in Rune (Rust). Detection still runs in the
//! Python v5 engine, started as a child process (`engine_v6.py`): settings and commands go to its
//! stdin as JSON lines, finished frames (RGBA) and stats come back on its stdout.
//!
//! Installed: runs `MotionEngine.exe` beside this exe (build_v6.ps1). From source: `cargo run` from
//! `studio_v6/`. Python: `MOTION_PYTHON`, else `<project>/.venv5/Scripts/python.exe`
//! (`.venv5/bin/python3` on macOS/Linux), else `python` on PATH. On macOS/Linux the engine needs
//! `onnxruntime` instead of `onnxruntime-directml` and runs on the processor.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::process::{ChildStdin, Command, Stdio};
use std::sync::{Arc, Mutex, OnceLock};

use rune::tok::{radius, space, type_};
use rune::{AppSpec, Color, Cx, Drag, El, FileDialogOptions, Phase, Pixels, ScrollSpec, SurfaceFit, TextEdit, Tx, Waker, col, el, row, text, text_input};
use rune_kit::{Button, ColorPicker, Hsv, Kit, PaletteSeed, SegmentedControl, Slider, Switch};
use serde_json::{Map, Value, json};

mod art;

/// RTSP path of the main stream, by CCTV brand (same table as v5).
const BRANDS: &[(&str, &str)] = &[
    ("Hikvision", "/Streaming/Channels/101"),
    ("Dahua / Amcrest", "/cam/realmonitor?channel=1&subtype=0"),
    ("Reolink", "/h264Preview_01_main"),
    ("TP-Link Tapo", "/stream1"),
    ("Uniview", "/media/video1"),
    ("Other", ""),
];

/// The Add camera form. kind: 0 = phone (IP Webcam app), 1 = CCTV (RTSP), 2 = full address.
struct AddCam { kind: usize, brand: usize, name: TextEdit, ip: TextEdit, port: TextEdit, user: TextEdit, pass: TextEdit, path: TextEdit, probe: Option<(bool, String)>, testing: bool }

impl AddCam {
    fn new() -> AddCam {
        let e = || TextEdit::new("");
        AddCam { kind: 0, brand: 0, name: e(), ip: e(), port: e(), user: e(), pass: e(), path: TextEdit::new(BRANDS[0].1), probe: None, testing: false }
    }

    /// motion_studio.camera_url
    fn url(&self) -> String {
        let ip = self.ip.text.trim();
        let port = self.port.text.trim();
        match self.kind {
            0 => format!("http://{ip}:{}/video", if port.is_empty() { "8080" } else { port }),
            1 => {
                let user = self.user.text.trim();
                let auth = if user.is_empty() { String::new() } else { format!("{}:{}@", urlencode(user), urlencode(&self.pass.text)) };
                let path = self.path.text.trim();
                let slash = if path.is_empty() || path.starts_with('/') { "" } else { "/" };
                format!("rtsp://{auth}{ip}:{}{slash}{path}", if port.is_empty() { "554" } else { port })
            }
            _ => ip.to_string(),
        }
    }
}

fn urlencode(s: &str) -> String {
    s.bytes().map(|b| match b {
        b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'_' | b'.' | b'~' => (b as char).to_string(),
        _ => format!("%{b:02X}"),
    }).collect()
}

// ---------------------------------------------------------------- themes (same palettes as v5)
// window, settings panel, buttons, borders, text, hint text, accent, moving, stopped, untouched, sunk, video backdrop
const THEMES: &[(&str, [&str; 12])] = &[
    ("Catppuccin Mocha", ["#1e1e2e", "#181825", "#313244", "#45475a", "#cdd6f4", "#a6adc8", "#cba6f7", "#a6e3a1", "#f38ba8", "#9399b2", "#11111b", "#11111b"]),
    ("Catppuccin Latte", ["#eff1f5", "#e6e9ef", "#ccd0da", "#bcc0cc", "#4c4f69", "#6c6f85", "#8839ef", "#40a02b", "#d20f39", "#7c7f93", "#dce0e8", "#dce0e8"]),
    ("Dracula", ["#282a36", "#21222c", "#343746", "#44475a", "#f8f8f2", "#9aa2c4", "#bd93f9", "#50fa7b", "#ff5555", "#a8aecb", "#191a21", "#191a21"]),
    ("Tokyo Night", ["#1a1b26", "#16161e", "#24283b", "#3b4261", "#c0caf5", "#9aa5ce", "#7aa2f7", "#9ece6a", "#f7768e", "#a9b1d6", "#101014", "#101014"]),
    ("GitHub Dark", ["#0d1117", "#161b22", "#21262d", "#30363d", "#e6edf3", "#8b949e", "#2f81f7", "#3fb950", "#f85149", "#b1bac4", "#010409", "#010409"]),
    ("GitHub Light", ["#ffffff", "#f6f8fa", "#eaeef2", "#d0d7de", "#1f2328", "#656d76", "#0969da", "#1a7f37", "#cf222e", "#6e7781", "#ffffff", "#eaeef2"]),
    ("One Dark", ["#282c34", "#21252b", "#2c313a", "#3e4451", "#abb2bf", "#8b919d", "#61afef", "#98c379", "#e06c75", "#abb2bf", "#1b1f24", "#1b1f24"]),
    ("Nord", ["#2e3440", "#3b4252", "#434c5e", "#4c566a", "#eceff4", "#a9b3c4", "#88c0d0", "#a3be8c", "#bf616a", "#d8dee9", "#272c36", "#242933"]),
    ("Gruvbox Dark", ["#282828", "#1d2021", "#3c3836", "#504945", "#ebdbb2", "#a89984", "#fabd2f", "#b8bb26", "#fb4934", "#a89984", "#141617", "#141617"]),
];
const BG: usize = 0;
const PANEL: usize = 1;
const LINE: usize = 3;
const INK: usize = 4;
const MUTED: usize = 5;
const ACCENT: usize = 6;
const GO: usize = 7;
const STOP: usize = 8;
const IDLE: usize = 9;
const VIDEO: usize = 11;

fn hex(c: &str) -> Color { rune::color::hex(c).unwrap_or(Color::TRANSPARENT) }

fn kit(theme: usize) -> &'static Kit {
    static KITS: OnceLock<Vec<Kit>> = OnceLock::new();
    &KITS.get_or_init(|| {
        THEMES.iter().map(|(_, c)| Kit::from_palette(PaletteSeed { bg: hex(c[BG]), fg: hex(c[INK]), accent: hex(c[ACCENT]) })).collect()
    })[theme]
}

// ---------------------------------------------------------------- settings (motion_v4.Settings)
const DEFAULTS: &str = r##"{"show": "everything", "people": true, "objects": true, "move_ratio": 0.08,
 "shape_change": 0.5, "confirm": 2, "still_seconds": 1.0, "camera_fix": true, "entering": true, "edge": 0.02,
 "group_parts": true, "part_overlap": 0.7, "depth_check": true, "depth_tolerance": 0.25, "depth_meter": true,
 "depth_view": false, "depth_every": 3, "conf": 0.25, "fine_motion": false, "fine_change": 0.001, "imgsz": 0, "masks": true, "labels": true,
 "zone": [], "gpu": true, "detect_every": 1, "save_events": true, "save_clips": false,
 "color_moving": "#a6e3a1", "color_still": "#f38ba8", "color_idle": "#9399b2", "theme": "Catppuccin Mocha", "cameras": []}"##;

/// Settings presets: (name, what it's for, changes from DEFAULTS). Picking one resets every
/// detection setting to DEFAULTS plus its changes; colours, theme and saved cameras are left alone.
/// No preset is stored: the panel shows whichever preset the current settings match, else Custom.
const PRESETS: &[(&str, &str, &str)] = &[
    ("Street", "Roads, crossings, traffic. Everything the camera sees, people and ~600 kinds of things.", "{}"),
    // tuned on laptop-webcam clips at the live 640x480 / frame-dropping rate: ~23 fps vs ~10 on
    // Street. Auto detail upscales the webcam to 1280 and cut body outlines flat across the head;
    // camera fix off because a person filling the frame was read as the camera moving; at 50%
    // pose change a seated person turning their head never counted as moving.
    ("Laptop", "One or two people close to a laptop webcam. People only, outlined at the webcam's own size, and small gestures count as moving.",
     r##"{"objects": false, "imgsz": 640, "camera_fix": false, "shape_change": 0.2}"##),
    // Laptop + the v6 small-motion check. On the laptop clips a still person measured 0-0.04%
    // of the picture changing inside their outline, talking or fidgeting 0.1-1%+.
    ("Close-up", "Laptop, plus small movements: talking, blinking and hand moves count as moving.",
     r##"{"objects": false, "imgsz": 640, "camera_fix": false, "shape_change": 0.2, "fine_motion": true}"##),
    ("Crowd", "Stations and busy squares. People only, at full detail to catch small and far people.",
     r##"{"objects": false, "imgsz": 1920}"##),
];
/// Left alone by presets: the look, saved cameras, and per-machine choices (zone, GPU, saving).
const LOOK: &[&str] = &["color_moving", "color_still", "color_idle", "theme", "cameras", "zone", "gpu", "save_events", "save_clips"];

/// DEFAULTS minus look, plus preset i's changes.
fn preset(i: usize) -> Map<String, Value> {
    let mut m: Map<String, Value> = serde_json::from_str(DEFAULTS).unwrap();
    m.retain(|k, _| !LOOK.contains(&k.as_str()));
    if let Ok(Value::Object(d)) = serde_json::from_str(PRESETS[i].2) { m.extend(d); }
    m
}

#[derive(Clone, Copy)]
enum Fmt { Pct, Pct1, Pct2, Secs, Int, Frames }

enum Kind {
    Toggle,
    Slider { lo: f32, hi: f32, step: f32, fmt: Fmt },
    Choice(&'static [(&'static str, &'static str)]), // (JSON value, label)
}

enum Item { Section(&'static str), Row(&'static str, &'static str, &'static str, Kind) }

fn form() -> Vec<Item> {
    use Item::{Row, Section};
    use Kind::*;
    let sl = |lo, hi, step, fmt| Slider { lo, hi, step, fmt };
    vec![
        Section("What to show"),
        Row("show", "Boxes", "Box everything the camera sees from the start, or only things once they move.",
            Choice(&[("\"everything\"", "Everything"), ("\"moved\"", "Only things that moved")])),
        Row("people", "People", "Find people and outline their bodies.", Toggle),
        Row("objects", "Objects", "Find vehicles, signs, trees, animals and about 600 other kinds of things.", Toggle),
        Row("masks", "Body outlines", "Draw people as their body shape instead of a box.", Toggle),
        Row("labels", "Labels", "Show the name and state above each box.", Toggle),
        Section("Connected parts"),
        Row("group_parts", "Group parts into one thing", "A bicycle's wheels, a car's plate and doors become part of the bicycle or car. Turn off to box every part on its own.", Toggle),
        Row("part_overlap", "How far inside", "A part has to sit at least this far inside the bigger box.", sl(0.4, 1.0, 0.05, Fmt::Pct)),
        Row("depth_check", "Use depth", "Only group things at the same distance from the camera, so a car parked in front of a building isn't swallowed by the building. People are never grouped into anything.", Toggle),
        Row("depth_tolerance", "Depth difference allowed", "How different in distance a part may be and still count as part of the bigger thing.", sl(0.02, 0.4, 0.02, Fmt::Pct)),
        Section("Depth"),
        Row("depth_meter", "Depth meter", "A bar beside every box: the fuller it is, the closer the thing is.", Toggle),
        Row("depth_view", "Depth picture", "Show the whole depth map in the corner. Warm = near, cool = far.", Toggle),
        Row("depth_every", "Measure depth every", "Fewer measurements = faster video.", sl(1.0, 10.0, 1.0, Fmt::Frames)),
        Section("Movement"),
        Row("move_ratio", "Movement needed", "How far a box must shift, as a share of its own height, to count as moving. Near and far things are judged alike.", sl(0.02, 0.3, 0.01, Fmt::Pct)),
        Row("shape_change", "Pose change needed", "For people standing in place: how much new body area (an arm going up) counts as moving.", sl(0.1, 1.5, 0.05, Fmt::Pct)),
        Row("fine_motion", "Small movements", "Also count talking, blinking and small hand moves: pixels changing inside a person's outline. For a webcam close-up; in a busy scene it makes everyone green.", Toggle),
        Row("fine_change", "Small movement needed", "How much of the picture must change inside a person. A still person measures 0 to 0.04%; talking 0.1% and up.", sl(0.0002, 0.01, 0.0002, Fmt::Pct2)),
        Row("confirm", "Frames to confirm", "Ignores one-frame glitches. Higher = calmer but slower to react.", sl(1.0, 6.0, 1.0, Fmt::Int)),
        Row("still_seconds", "Stop delay", "How long without moving before green turns red.", sl(0.2, 4.0, 0.1, Fmt::Secs)),
        Section("Edges and camera"),
        Row("entering", "Arrivals are moving", "Anything that comes in from the edge of the picture is green from its first frame.", Toggle),
        Row("edge", "Edge width", "How close to the edge something must first appear to count as arriving.", sl(0.005, 0.08, 0.005, Fmt::Pct1)),
        Row("camera_fix", "Remove camera shake", "Measures how the camera itself moved and subtracts it, so a shaky or panning camera doesn't make everything look like it moves.", Toggle),
        Section("Speed"),
        Row("gpu", "Use graphics card", "Run detection on the graphics card (any DirectX 12 card). Turn off to use the processor only: much slower, but works on any PC.", Toggle),
        Row("detect_every", "Find things every", "Run the detector only every few frames and slide the boxes along in between. 3 frames is about twice as fast; movement is noticed a little later.", sl(1.0, 5.0, 1.0, Fmt::Frames)),
        Section("Saving"),
        Row("save_events", "Event log", "Write every \"started moving\" and \"stopped\" to events.csv, with the time and what it was.", Toggle),
        Row("save_clips", "Save clips", "Save a video clip of every movement, from 3 s before it starts to 3 s after it stops.", Toggle),
        Section("Detection"),
        Row("conf", "Certainty needed", "How sure the detector must be before it draws a box. Lower finds more, with more mistakes.", sl(0.05, 0.9, 0.05, Fmt::Pct)),
        Row("imgsz", "Detail", "Higher detail finds small and far-away things but runs slower.",
            Choice(&[("0", "Auto"), ("640", "640"), ("960", "960"), ("1280", "1280"), ("1920", "1920")])),
    ]
}

fn show(v: f64, fmt: Fmt) -> String {
    match fmt {
        Fmt::Pct => format!("{:.0}%", v * 100.0),
        Fmt::Pct1 => format!("{:.1}%", v * 100.0),
        Fmt::Pct2 => format!("{:.2}%", v * 100.0),
        Fmt::Secs => format!("{v:.1} s"),
        Fmt::Int => format!("{v:.0}"),
        Fmt::Frames => format!("{v:.0} frame{}", if v > 1.0 { "s" } else { "" }),
    }
}

// ---------------------------------------------------------------- engine process
#[derive(Default)]
struct Inbox { status: Option<String>, stats: Option<Value>, ended: bool, probe: Option<(bool, String)>, size: Option<(f32, f32)>, events: Vec<(String, String)>, folder: Option<String> }

fn project_root() -> PathBuf {
    let starts = [std::env::current_exe().ok(), std::env::current_dir().ok()];
    for start in starts.into_iter().flatten() {
        if let Some(dir) = start.ancestors().find(|d| d.join("engine_v6.py").is_file()) {
            return dir.to_path_buf();
        }
    }
    PathBuf::from(".")
}

fn python(root: &Path) -> PathBuf {
    if let Ok(p) = std::env::var("MOTION_PYTHON") {
        return p.into();
    }
    let venv = if cfg!(windows) { root.join(".venv5").join("Scripts").join("python.exe") } else { root.join(".venv5").join("bin").join("python3") };
    if venv.is_file() { venv } else { "python".into() }
}

/// Reads the engine's stdout: u32 LE header length, JSON header, then w*h*4 RGBA bytes if the header has "w".
fn read_engine(mut out: impl Read, pixels: Pixels, inbox: Arc<Mutex<Inbox>>, waker: Waker) {
    let mut len = [0u8; 4];
    loop {
        let head: Value = (|| {
            out.read_exact(&mut len).ok()?;
            let mut h = vec![0; u32::from_le_bytes(len) as usize];
            out.read_exact(&mut h).ok()?;
            serde_json::from_slice(&h).ok()
        })()
        .unwrap_or(json!({"status": "The engine stopped. Details are in engine.log.", "ended": true, "dead": true}));
        if let (Some(w), Some(h)) = (head["w"].as_u64(), head["h"].as_u64()) {
            let mut rgba = vec![0; (w * h * 4) as usize];
            if out.read_exact(&mut rgba).is_err() {
                continue; // next read fails too and reports the dead engine
            }
            pixels.set(w as u32, h as u32, rgba);
        }
        let ev: Vec<(String, String)> = head["ev"].as_array().into_iter().flatten()
            .map(|e| (e["t"].as_str().unwrap_or("").into(), e["text"].as_str().unwrap_or("").into())).collect();
        {
            let mut ib = inbox.lock().unwrap();
            if let Some(s) = head["status"].as_str() { ib.status = Some(s.into()); }
            if !head["st"].is_null() { ib.stats = Some(head["st"].clone()); }
            ib.ended |= head["ended"] == true;
            if let Some(ok) = head["ok"].as_bool() { ib.probe = Some((ok, head["help"].as_str().unwrap_or("").into())); }
            if let (Some(w), Some(h)) = (head["w"].as_f64(), head["h"].as_f64()) { ib.size = Some((w as f32, h as f32)); }
            if let Some(f) = head["folder"].as_str() { ib.folder = Some(f.into()); }
            ib.events.extend(ev);
        }
        waker();
        if head["dead"] == true {
            return;
        }
    }
}

// ---------------------------------------------------------------- app state
struct App {
    cfg: Map<String, Value>,
    cfg_path: PathBuf,
    pixels: Pixels,
    inbox: Arc<Mutex<Inbox>>,
    engine: Option<ChildStdin>,
    source: Option<Value>,
    playing: bool,
    paused: bool,
    recording: bool,
    cams_open: bool,
    status: String,
    stats: Option<Value>,
    adding: Option<AddCam>,
    picking: Option<&'static str>, // box colour whose picker is open
    t: f32,                        // seconds since start, drives the pictures
    frame: (f32, f32),             // size of the last video frame
    drag: Option<[f32; 4]>,        // zone being drawn: x1, y1, x2, y2 in stage points
    events: Vec<(String, String)>, // (time, text), newest last
    folder: String,                // where events.csv and clips go
}

fn init() -> App {
    // Windows: %APPDATA%; macOS/Linux: ~/.config
    let base = std::env::var("APPDATA").map(PathBuf::from).or_else(|_| std::env::var("HOME").map(|h| PathBuf::from(h).join(".config")));
    let dir = base.unwrap_or_else(|_| ".".into()).join("MotionStudio6");
    let _ = std::fs::create_dir_all(&dir);
    let cfg_path = dir.join("settings.json");
    let mut cfg: Map<String, Value> = serde_json::from_str(DEFAULTS).unwrap();
    if let Ok(Value::Object(saved)) = std::fs::read_to_string(&cfg_path).map(|t| serde_json::from_str(&t).unwrap_or(Value::Null)) {
        for (k, v) in saved {
            if cfg.contains_key(&k) { cfg.insert(k, v); }
        }
    }
    App {
        cfg, cfg_path, pixels: Pixels::new(), inbox: Default::default(), engine: None, source: None,
        playing: false, paused: false, recording: false, cams_open: false,
        status: "Pick a video to start.".into(), stats: None, adding: None, picking: None, t: 0.0,
        frame: (0.0, 0.0), drag: None, events: Vec::new(), folder: String::new(),
    }
}

/// The installed app: `MotionEngine.exe` (the frozen Python engine) next to this exe.
fn bundled_engine() -> Option<PathBuf> {
    let name = if cfg!(windows) { "MotionEngine.exe" } else { "MotionEngine" };
    std::env::current_exe().ok()?.parent().map(|d| d.join(name)).filter(|p| p.is_file())
}

fn setup(s: &mut App, waker: Waker) {
    let log = std::fs::File::create(s.cfg_path.with_file_name("engine.log")).ok();
    let bundled = bundled_engine();
    let mut cmd = match &bundled {
        Some(exe) => { let mut c = Command::new(exe); c.current_dir(exe.parent().unwrap()); c }
        None => {
            let root = project_root();
            let mut c = Command::new(python(&root));
            c.arg("-u").arg(root.join("engine_v6.py")).current_dir(&root);
            c
        }
    };
    cmd.stdin(Stdio::piped()).stdout(Stdio::piped())
        .stderr(log.map(Stdio::from).unwrap_or(Stdio::null()));
    #[cfg(windows)]
    std::os::windows::process::CommandExt::creation_flags(&mut cmd, 0x0800_0000); // CREATE_NO_WINDOW
    match cmd.spawn() {
        Ok(mut child) => {
            s.engine = child.stdin.take();
            let (out, pixels, inbox) = (child.stdout.take().unwrap(), s.pixels.clone(), s.inbox.clone());
            std::thread::spawn(move || read_engine(out, pixels, inbox, waker));
            s.push_settings();
            if let Some(path) = std::env::args().skip(1).find(|a| Path::new(a).is_file()) {
                s.open(path.into()); // `motion-studio clip.mp4`, or a video dropped on the .exe
            }
        }
        Err(e) if bundled.is_some() => s.status = format!("Couldn't start MotionEngine.exe ({e}). Reinstalling Motion Studio should fix it."),
        Err(e) => s.status = format!("Couldn't start the engine ({e}). Set MOTION_PYTHON to the v5 Python."),
    }
}

fn poll(s: &mut App, now: f64, tx: &mut Tx) -> bool {
    // ponytail: the pictures re-run the whole view at 30 fps; memo the panel if that ever shows in a profile
    let tick = now as f32 - s.t >= 1.0 / 30.0;
    if tick { s.t = now as f32; }
    tx.wake_after(std::time::Duration::from_millis(33)); // without this, poll (and the pictures) only ran on input
    let mut ib = s.inbox.lock().unwrap();
    if let (Some(p), Some(add)) = (ib.probe.take(), s.adding.as_mut()) {
        add.probe = Some(p);
        add.testing = false;
    }
    let changed = tick || ib.status.is_some() || ib.stats.is_some() || ib.ended;
    if let Some(size) = ib.size.take() { s.frame = size; }
    if let Some(f) = ib.folder.take() { s.folder = f; }
    s.events.append(&mut ib.events);
    let n = s.events.len();
    if n > 200 { s.events.drain(..n - 200); }
    if let Some(st) = ib.status.take() { s.status = st; }
    if let Some(st) = ib.stats.take() {
        s.stats = Some(st);
        s.status = format!("Playing {}{}", s.describe(), if s.recording { "   ·   recording" } else { "" });
    }
    if std::mem::take(&mut ib.ended) {
        s.playing = false;
        s.recording = false;
    }
    changed
}

impl App {
    fn send(&mut self, msg: Value) {
        if let Some(stdin) = &mut self.engine {
            if writeln!(stdin, "{msg}").and_then(|_| stdin.flush()).is_err() {
                self.engine = None;
            }
        }
    }

    fn push_settings(&mut self) {
        let mut m = self.cfg.clone();
        m.insert("cmd".into(), "settings".into());
        self.send(Value::Object(m));
    }

    fn set(&mut self, key: &str, v: Value) {
        self.cfg.insert(key.into(), v);
        self.save();
    }

    fn save(&mut self) {
        // ponytail: saves on every slider step; a few hundred bytes, debounce if it ever shows up
        let _ = std::fs::write(&self.cfg_path, serde_json::to_string_pretty(&self.cfg).unwrap());
        self.push_settings();
    }

    fn pick_preset(&mut self, i: usize) {
        self.cfg.extend(preset(i));
        self.save();
    }

    /// The preset the current settings match, if any.
    fn preset_now(&self) -> Option<usize> {
        (0..PRESETS.len()).find(|&i| preset(i).iter().all(|(k, v)| self.cfg.get(k) == Some(v)))
    }

    fn num(&self, key: &str) -> f64 { self.cfg[key].as_f64().unwrap_or(0.0) }

    fn theme(&self) -> usize { THEMES.iter().position(|(n, _)| self.cfg["theme"] == *n).unwrap_or(0) }

    fn pick_theme(&mut self, i: usize) {
        let c = THEMES[i].1;
        for (k, idx) in [("color_moving", GO), ("color_still", STOP), ("color_idle", IDLE)] {
            self.cfg.insert(k.into(), c[idx].into());
        }
        self.set("theme", THEMES[i].0.into());
    }

    fn reset(&mut self) {
        let cams = self.cfg["cameras"].clone(); // resetting settings doesn't forget saved cameras
        self.cfg = serde_json::from_str(DEFAULTS).unwrap();
        self.set("cameras", cams);
    }

    fn open(&mut self, source: Value) {
        self.send(json!({"cmd": "open", "source": source}));
        self.source = Some(source);
        (self.playing, self.paused, self.recording, self.stats) = (true, false, false, None);
    }

    fn play_pause(&mut self) {
        if !self.playing {
            if let Some(src) = self.source.clone() { self.open(src); }
            return;
        }
        self.paused = !self.paused;
        let on = self.paused;
        self.send(json!({"cmd": "pause", "on": on}));
        if on { self.status = "Paused".into(); }
    }

    fn describe(&self) -> String {
        match &self.source {
            Some(Value::Number(n)) => format!("webcam {}", n.as_u64().unwrap_or(0) + 1),
            Some(Value::String(p)) => {
                if let Some(c) = self.cfg["cameras"].as_array().and_then(|cs| cs.iter().find(|c| c["url"] == *p)) {
                    return c["name"].as_str().unwrap_or(p).into();
                }
                if p.contains("://") { hide_password(p) } else { Path::new(p).file_name().map_or(p.clone(), |f| f.to_string_lossy().into()) }
            }
            _ => String::new(),
        }
    }

    fn add_camera(&mut self) {
        let Some(add) = self.adding.take() else { return };
        let url = add.url();
        let name = match add.name.text.trim() {
            "" => format!("{} {}", ["Phone", "CCTV", "Camera"][add.kind], add.ip.text.trim()),
            n => n.to_string(),
        };
        let mut cams: Vec<Value> = self.cfg["cameras"].as_array().cloned().unwrap_or_default();
        cams.retain(|c| c["name"] != name.as_str());
        cams.push(json!({"name": name, "url": url}));
        self.set("cameras", cams.into());
        self.open(url.into());
    }

    fn test_camera(&mut self) {
        let Some(add) = self.adding.as_mut() else { return };
        let url = add.url();
        (add.testing, add.probe) = (true, None);
        self.send(json!({"cmd": "probe", "source": url}));
    }

    fn set_color(&mut self, key: &str, hsv: Hsv) {
        let [r, g, b] = hsv.to_srgb().map(|c| (c.clamp(0.0, 1.0) * 255.0).round() as u8);
        self.set(key, format!("#{r:02x}{g:02x}{b:02x}").into());
    }

    /// Drawing the zone on the stage: a drag sets it, a click (no drag) leaves it as it is.
    fn drag_zone(&mut self, d: &Drag) {
        let fit = fit_rect(self.frame, (d.w, d.h));
        let clamp = |x: f32, y: f32| match fit {
            Some([fx, fy, fw, fh]) => [x.clamp(fx, fx + fw), y.clamp(fy, fy + fh)],
            None => [x, y],
        };
        let ([x1, y1], [x2, y2]) = (clamp(d.start_x, d.start_y), clamp(d.x, d.y));
        match d.phase {
            Phase::Down | Phase::Move => self.drag = Some([x1, y1, x2, y2]),
            Phase::Up => {
                self.drag = None;
                if let (false, Some(z)) = (d.cancelled(), fit.and_then(|f| zone([x1, y1, x2, y2], f))) {
                    self.set("zone", json!(z));
                }
            }
        }
    }

    fn forget_camera(&mut self, url: &str) {
        let cams: Vec<Value> = self.cfg["cameras"].as_array().cloned().unwrap_or_default().into_iter().filter(|c| c["url"] != url).collect();
        self.set("cameras", cams.into());
    }
}

/// Where a `frame`-sized picture lands inside a `stage`-sized box with SurfaceFit::Fit: [x, y, w, h].
fn fit_rect(frame: (f32, f32), stage: (f32, f32)) -> Option<[f32; 4]> {
    if frame.0 <= 0.0 || frame.1 <= 0.0 { return None; }
    let k = (stage.0 / frame.0).min(stage.1 / frame.1);
    let (w, h) = (frame.0 * k, frame.1 * k);
    Some([(stage.0 - w) / 2.0, (stage.1 - h) / 2.0, w, h])
}

/// A dragged box (stage points) as fractions of the picture [x1, y1, x2, y2], or None if it's
/// too small to be meant (a click).
fn zone(b: [f32; 4], fit: [f32; 4]) -> Option<[f64; 4]> {
    let fx = |x: f32| (((x - fit[0]) / fit[2]).clamp(0.0, 1.0) * 1000.0).round() as f64 / 1000.0;
    let fy = |y: f32| (((y - fit[1]) / fit[3]).clamp(0.0, 1.0) * 1000.0).round() as f64 / 1000.0;
    let (x1, x2) = (fx(b[0].min(b[2])), fx(b[0].max(b[2])));
    let (y1, y2) = (fy(b[1].min(b[3])), fy(b[1].max(b[3])));
    (x2 - x1 >= 0.02 && y2 - y1 >= 0.02).then_some([x1, y1, x2, y2])
}

/// rtsp://user:pass@host → rtsp://user:•••@host
fn hide_password(url: &str) -> String {
    match (url.find("://"), url.rfind('@')) {
        (Some(s), Some(at)) if at > s => match url[s + 3..at].find(':') {
            Some(c) => format!("{}•••{}", &url[..s + 3 + c + 1], &url[at..]),
            None => url.into(),
        },
        _ => url.into(),
    }
}

// ---------------------------------------------------------------- view
fn open_dialog(_: &mut App, tx: &mut Tx) {
    let exts = ["mp4", "avi", "mov", "mkv", "webm"].map(String::from).to_vec();
    let opts = FileDialogOptions { title: "Open video".into(), filters: vec![("Videos".into(), exts)], ..Default::default() };
    tx.open_file(opts, |s: &mut App, r, _| {
        if let Ok(Some(p)) = r { s.open(p.to_string_lossy().into_owned().into()); }
    });
}

fn record(s: &mut App, tx: &mut Tx) {
    if s.recording {
        s.recording = false;
        s.send(json!({"cmd": "record", "path": null}));
        return;
    }
    let opts = FileDialogOptions { title: "Save recording".into(), file_name: Some("motion_recording.mp4".into()), ..Default::default() };
    tx.save_file(opts, |s: &mut App, r, _| {
        if let Ok(Some(p)) = r {
            s.recording = true;
            s.send(json!({"cmd": "record", "path": p.to_string_lossy()}));
        }
    });
}

fn pal(s: &App, c: &[&str; 12]) -> art::Pal {
    let user = |k: &str, d: usize| hex(s.cfg[k].as_str().unwrap_or(c[d]));
    art::Pal {
        ink: hex(c[INK]), muted: hex(c[MUTED]), line: hex(c[LINE]), accent: hex(c[ACCENT]),
        go: user("color_moving", GO), stop: user("color_still", STOP), idle: user("color_idle", IDLE), sunk: hex(c[10]),
    }
}

impl art::Get for App {
    fn f(&self, key: &str) -> f32 { self.num(key) as f32 }
    fn b(&self, key: &str) -> bool { self.cfg[key] == true }
    fn s(&self, key: &str) -> String { self.cfg[key].as_str().unwrap_or("").into() }
}

/// Signal lamp: glows in its colour while anything is in that state.
fn lamp(word: &str, n: i64, what: &str, on: Color, c: &[&str; 12]) -> El {
    let lit = n > 0;
    let mut bulb = el().size(14.0, 14.0).radius(7.0).fill(if lit { on } else { hex(c[LINE]) });
    if lit { bulb = bulb.shadow(0.0, 12.0, on.alpha(0.9)); }
    row().gap(space::S2).center_y().px(space::S3).py(space::S2).radius(radius::MD)
        .fill(if lit { on.alpha(0.16) } else { Color::TRANSPARENT })
        .border(1.0, if lit { on.alpha(0.8) } else { hex(c[LINE]) })
        .motion(rune::tok::motion::SNAPPY)
        .child(bulb)
        .child(text(n.to_string()).font(rune::TextStyle::new(20.0, 700.0)).color(if lit { on } else { hex(c[MUTED]) }))
        .child(col().child(text(word).font(type_::TITLE).color(if lit { on } else { hex(c[MUTED]) }))
            .child(text(what).font(type_::LABEL).color(hex(c[MUTED]))))
}

fn field(edit: &TextEdit, label: &str, hint: &str, secure: bool, w: f32, c: &[&str; 12], get: fn(&mut App) -> &mut TextEdit) -> El {
    let mut input = text_input(edit, type_::BODY).key(format!("{label}-input")).label(label).color(hex(c[INK])).grow(1.0)
        .placeholder(hint, hex(c[MUTED]).alpha(0.7)).on_edit(get);
    if secure { input = input.secure(); }
    col().gap(space::S1)
        .child(text(label.to_string()).font(type_::LABEL).color(hex(c[MUTED])))
        .child(row().key(label.to_string()).w(w).h(34.0).px(space::S2).radius(radius::MD).center_y()
            .fill(hex(c[2])).border(1.0, hex(c[LINE])).child(input))
}

fn add_cam_form(add: &AddCam, k: &'static Kit, c: &[&str; 12]) -> El {
    let (ink, muted) = (hex(c[INK]), hex(c[MUTED]));
    fn a(s: &mut App) -> &mut AddCam { s.adding.as_mut().expect("form shown only while adding") }
    let mut body = col().gap(space::S3)
        .child(text("Add a camera").font(rune::TextStyle::new(20.0, 600.0)).color(ink))
        .child(SegmentedControl::new(&["Phone", "CCTV / recorder", "Full address"], Some(add.kind)).fit()
            .label("Camera kind").on_pick(move |s: &mut App, i, _| { a(s).kind = i; a(s).probe = None; }).build(k));
    let hint = match add.kind {
        0 => "On the phone: install IP Webcam, tap Start server, and type the IP address it shows. Same Wi-Fi as this PC.",
        1 => "The camera's IP, its login, and the brand (the stream path depends on it). RTSP must be on in the camera's settings.",
        _ => "Any address OpenCV can open: rtsp://…, http://…/video, or a video stream URL.",
    };
    body = body.child(text(hint).font(type_::LABEL).color(muted).wrap());
    match add.kind {
        0 => body = body.child(row().gap(space::S3)
            .child(field(&add.ip, "IP address", "192.168.1.20", false, 220.0, c, |s| &mut a(s).ip))
            .child(field(&add.port, "Port", "8080", false, 100.0, c, |s| &mut a(s).port))),
        1 => {
            let mut brands = row().gap(space::S2).wrap();
            for (i, (name, path)) in BRANDS.iter().enumerate() {
                let on = add.brand == i;
                brands = brands.child(row().key(*name).px(space::S3).h(28.0).center_y().radius(14.0)
                    .fill(if on { hex(c[ACCENT]).alpha(0.22) } else { hex(c[2]) })
                    .border(1.0, if on { hex(c[ACCENT]) } else { hex(c[LINE]) })
                    .role("radio").label(*name).checked(on).focusable(true).cursor(rune::Cursor::Pointer)
                    .on_press(move |s: &mut App| { let f = a(s); f.brand = i; f.path = TextEdit::new(*path); })
                    .child(text(*name).font(type_::LABEL).color(if on { ink } else { muted })));
            }
            body = body.child(brands)
                .child(row().gap(space::S3)
                    .child(field(&add.ip, "IP address", "192.168.1.64", false, 220.0, c, |s| &mut a(s).ip))
                    .child(field(&add.port, "Port", "554", false, 100.0, c, |s| &mut a(s).port)))
                .child(row().gap(space::S3)
                    .child(field(&add.user, "Username", "admin", false, 160.0, c, |s| &mut a(s).user))
                    .child(field(&add.pass, "Password", "", true, 160.0, c, |s| &mut a(s).pass)))
                .child(field(&add.path, "Stream path", "/stream1", false, 340.0, c, |s| &mut a(s).path));
        }
        _ => body = body.child(field(&add.ip, "Address", "rtsp://user:pass@192.168.1.64:554/stream1", false, 460.0, c, |s| &mut a(s).ip)),
    }
    body = body.child(field(&add.name, "Name (optional)", "Front door", false, 340.0, c, |s| &mut a(s).name))
        .child(text(format!("Connects to  {}", hide_password(&add.url()))).font(type_::MONO_CAPTION).color(hex(c[ACCENT])));
    if add.testing {
        body = body.child(text("Testing… (up to 8 s)").font(type_::LABEL).color(muted));
    } else if let Some((ok, help)) = &add.probe {
        let (col_, msg) = if *ok { (hex(c[GO]), "Picture received. Ready to add.".to_string()) } else { (hex(c[STOP]), format!("No picture. {help}")) };
        body = body.child(row().gap(space::S2).center_y().child(el().size(10.0, 10.0).radius(5.0).fill(col_))
            .child(text(msg).font(type_::LABEL).color(col_).wrap().grow(1.0)));
    }
    let empty = add.ip.text.trim().is_empty();
    body = body.child(row().gap(space::S2).pt(space::S2)
        .child(Button::new("Test connection").disabled(empty || add.testing).on_press(|s: &mut App| s.test_camera()).build(k))
        .child(el().grow(1.0))
        .child(Button::new("Cancel").on_press(|s: &mut App| s.adding = None).build(k))
        .child(Button::new("Add and connect").disabled(empty).on_press(|s: &mut App| s.add_camera()).build(k)));
    col().key("add-cam").w(600.0).padding(24.0).radius(radius::LG).fill(hex(c[PANEL])).border(1.0, hex(c[LINE]))
        .shadow(8.0, 32.0, Color::srgb(0x000000).alpha(0.45)).child(body)
}

fn view(s: &App, _cx: &mut Cx<App>) -> El {
    let ti = s.theme();
    let (k, c) = (kit(ti), &THEMES[ti].1);
    let (ink, muted) = (hex(c[INK]), hex(c[MUTED]));
    let p = pal(s, c);

    // top bar
    let play_label = if !s.playing || s.paused { "Play" } else { "Pause" };
    let top = row().gap(space::S2).center_y()
        .child(text("Motion Studio").font(rune::TextStyle::new(20.0, 600.0)).color(ink).grow(1.0))
        .child(Button::new("Open video").on_press(open_dialog).build(k))
        .child(Button::new(if s.cams_open { "Camera ▴" } else { "Camera ▾" }).on_press(|s: &mut App| s.cams_open = !s.cams_open).build(k))
        .child(Button::new(play_label).disabled(s.source.is_none()).on_press(|s: &mut App| s.play_pause()).build(k))
        .child(Button::new(if s.recording { "● Stop recording" } else { "Record" }).disabled(!s.playing).on_press(record).build(k));

    let mut left = col().key("left").grow(1.0).h_full().min_h(0.0).gap(space::S3).padding(16.0).child(top);

    if s.cams_open {
        let mut cams = row().key("cams").gap(space::S2).wrap();
        for i in 0..3u64 {
            let label = ["Webcam (built-in)", "Webcam 2 (USB)", "Webcam 3 (USB)"][i as usize];
            cams = cams.child(Button::new(label).on_press(move |s: &mut App| { s.cams_open = false; s.open(i.into()) }).build(k));
        }
        for cam in s.cfg["cameras"].as_array().into_iter().flatten() {
            let (name, url) = (cam["name"].as_str().unwrap_or("").to_string(), cam["url"].as_str().unwrap_or("").to_string());
            let u2 = url.clone();
            cams = cams.child(Button::new(name).on_press(move |s: &mut App| { s.cams_open = false; s.open(url.clone().into()) }).build(k))
                .child(Button::new("✕").help("Forget this camera").on_press(move |s: &mut App| s.forget_camera(&u2)).build(k));
        }
        cams = cams.child(Button::new("+ Add phone or CCTV camera…").on_press(|s: &mut App| { s.cams_open = false; s.adding = Some(AddCam::new()) }).build(k));
        left = left.child(cams);
    }

    let mut stage = el().key("stage").grow(1.0).w_full().min_h(0.0).radius(radius::LG).fill(hex(c[VIDEO])).center()
        .pixels_fit(&s.pixels, SurfaceFit::Fit)
        .on_drag(|s: &mut App, d: &mut Drag, _| if s.adding.is_none() && s.source.is_some() { s.drag_zone(d) })
        .on_drop_files(|s: &mut App, files, _| {
            if let Some(f) = files.first() { s.open(f.to_string_lossy().into_owned().into()); }
        });
    if let Some([x1, y1, x2, y2]) = s.drag {
        stage = stage.child(el().absolute(x1.min(x2), y1.min(y2)).size((x2 - x1).abs(), (y2 - y1).abs())
            .border(2.0, hex(c[ACCENT])).fill(hex(c[ACCENT]).alpha(0.12)));
    }
    if let Some(add) = &s.adding {
        stage = stage.child(add_cam_form(add, k, c));
    } else if s.source.is_none() {
        stage = stage.child(text("Open a video or start the webcam.\nYou can also drop a video file here.").font(rune::TextStyle::new(15.0, 500.0)).color(muted));
    }

    let st = s.stats.as_ref();
    let get = |k: &str| st.and_then(|v| v[k].as_f64()).unwrap_or(0.0);
    let plural = |n: f64, w: &str| format!("{n:.0} {w}{}", if n == 1.0 { "" } else { "s" });
    let info = if st.is_some() {
        format!("{} on screen   ·   {} grouped   ·   {:.1} fps on the {}", plural(get("things"), "thing"), plural(get("parts"), "part"), get("fps"),
            if get("gpu") > 0.0 { "graphics card" } else { "processor" })
    } else { String::new() };
    let readout = row().gap(space::S3).center_y()
        .child(lamp("GO", get("moving") as i64, "moving", p.go, c))
        .child(lamp("STOP", get("still") as i64, "stopped", p.stop, c))
        .child(text(info).font(type_::BODY).color(muted).grow(1.0));
    let has_zone = s.cfg["zone"].as_array().is_some_and(|z| z.len() == 4);
    let zone_bar = row().gap(space::S2).center_y()
        .child(text(if has_zone { "Only things inside the zone count. Drag on the video to draw a new one." }
            else { "Drag a box on the video to watch only that area." }).font(type_::LABEL).color(muted).grow(1.0))
        .child(Button::new("Clear zone").disabled(!has_zone).on_press(|s: &mut App| s.set("zone", json!([]))).build(k))
        .child(Button::new("Open saved folder").disabled(s.folder.is_empty()).on_press(|s: &mut App, tx: &mut Tx| {
            let _ = std::fs::create_dir_all(&s.folder);
            let _ = tx.open_path(&s.folder);
        }).build(k));
    let mut log = col().key("events").gap(2.0).h(80.0).min_h(0.0).scroll(ScrollSpec::default());
    if s.events.is_empty() {
        log = log.child(text("Events show up here: what started moving or stopped, and when.").font(type_::LABEL).color(muted));
    }
    for (t, what) in s.events.iter().rev().take(50) {
        let col_ = if what.ends_with("started moving") { p.go } else if what.ends_with("stopped") { p.stop } else { hex(c[ACCENT]) };
        log = log.child(row().gap(space::S3)
            .child(text(t.clone()).font(type_::MONO_CAPTION).color(muted).w(64.0))
            .child(text(what.clone()).font(type_::MONO_CAPTION).color(col_)));
    }

    let log = col().px(space::S3).py(space::S2).radius(radius::MD).fill(hex(c[VIDEO])).border(1.0, hex(c[LINE])).child(log);
    left = left.child(stage).child(readout).child(zone_bar).child(log)
        .child(text(s.status.clone()).key("status").font(type_::BODY).color(muted));

    // settings panel
    let section = |name: &str| text(name.to_string()).font(rune::TextStyle::new(18.0, 600.0)).color(ink).pt(20.0).pb(space::S1);
    let mut form_col = col().key("form").px(20.0).pb(20.0);
    let now = s.preset_now();
    let names: Vec<&str> = PRESETS.iter().map(|p| p.0).collect();
    form_col = form_col.child(section("Preset"))
        .child(SegmentedControl::new(&names, now).fit().label("Preset").on_pick(|s: &mut App, i, _| s.pick_preset(i)).build(k))
        .child(text(match now { Some(i) => PRESETS[i].1, None => "Custom: you've changed settings by hand. Pick a preset to start over from it." })
            .key("preset-hint").font(type_::LABEL).color(muted).wrap().pt(space::S1));
    for item in form() {
        form_col = form_col.child(match item {
            Item::Section(name) => section(name),
            Item::Row(key, title, hint, kind) => setting(s, k, c, &p, key, title, hint, kind),
        });
    }
    form_col = form_col.child(section("Look").pb(space::S3));
    let mut grid = col().gap(space::S2);
    for pair in (0..THEMES.len()).collect::<Vec<_>>().chunks(2) {
        let mut r = row().gap(space::S2);
        for &i in pair {
            let (name, tc) = THEMES[i];
            let sel = i == ti;
            r = r.child(
                row().key(name).w(196.0).h(64.0).px(space::S2).gap(space::S2).center_y().radius(radius::MD)
                    .fill(hex(tc[PANEL])).border(if sel { 2.0 } else { 1.0 }, hex(if sel { c[ACCENT] } else { c[LINE] }))
                    .role("button").label(format!("Use the {name} theme")).focusable(true).cursor(rune::Cursor::Pointer)
                    .on_press(move |s: &mut App| s.pick_theme(i))
                    .child(art::theme_preview(&tc, hex))
                    .child(col().gap(2.0)
                        .child(text(name).font(type_::LABEL).color(hex(tc[INK])).wrap())
                        .child(text(if sel { "in use" } else { "" }).font(type_::LABEL).color(hex(tc[MUTED])))),
            );
        }
        grid = grid.child(r);
    }
    form_col = form_col.child(grid)
        .child(text("Box colours").font(type_::TITLE).color(ink).pt(space::S3))
        .child(text("Picking a theme sets these to its colours. Change them here.").font(type_::LABEL).color(muted).pb(space::S1));
    for (key, label) in [("color_moving", "Moving"), ("color_still", "Stopped"), ("color_idle", "Hasn't moved")] {
        let cur = s.cfg[key].as_str().unwrap_or("#888888").to_string();
        let open = s.picking == Some(key);
        form_col = form_col.child(
            row().key(key).h(40.0).px(space::S2).gap(space::S3).center_y().radius(radius::MD)
                .hover(hex(c[2])).role("button").label(format!("{label} colour")).focusable(true).cursor(rune::Cursor::Pointer)
                .on_press(move |s: &mut App| s.picking = if s.picking == Some(key) { None } else { Some(key) })
                .child(el().size(28.0, 20.0).radius(5.0).fill(hex(&cur)).border(1.0, hex(c[LINE])).shadow(0.0, 8.0, hex(&cur).alpha(0.5)))
                .child(text(label).font(type_::BODY).color(ink).grow(1.0))
                .child(text(cur.clone()).font(type_::MONO_CAPTION).color(muted)),
        );
        if open {
            let mut hexes: Vec<&str> = Vec::new();
            for h in THEMES.iter().flat_map(|(_, t)| [t[GO], t[STOP], t[IDLE]]) {
                if !hexes.contains(&h) { hexes.push(h); }
            }
            let swatches: Vec<Hsv> = hexes.into_iter().filter_map(Hsv::from_hex).collect();
            form_col = form_col.child(
                el().py(space::S2).child(ColorPicker::new(Hsv::from_hex(&cur).unwrap_or(Hsv::new(0.0, 0.0, 0.5))).label(format!("{label} colour"))
                    .size(400.0, 150.0).swatches(swatches)
                    .on_change(move |s: &mut App, hsv, _| s.set_color(key, hsv))
                    .on_commit(move |s: &mut App, hsv, _| s.set_color(key, hsv))
                    .build(k)),
            );
        }
    }

    let panel = col().key("panel").w(440.0).h_full().fill(hex(c[PANEL])).border(1.0, hex(c[LINE]))
        .child(col().key("scroll").grow(1.0).min_h(0.0).scroll(ScrollSpec::default()).child(form_col))
        .child(
            row().px(20.0).py(space::S3).center_y()
                .child(text("Changes apply instantly and are saved.").font(type_::LABEL).color(muted).grow(1.0))
                .child(Button::new("Reset to defaults").on_press(|s: &mut App| s.reset()).build(k)),
        );

    row().w_full().h_full().fill(hex(c[BG])).child(left).child(panel)
}

#[allow(clippy::too_many_arguments)]
fn setting(s: &App, k: &'static Kit, c: &[&str; 12], p: &art::Pal, key: &'static str, title: &str, hint: &str, kind: Kind) -> El {
    let (ink, muted) = (hex(c[INK]), hex(c[MUTED]));
    let mut top = row().gap(space::S2).center_y().child(text(title.to_string()).font(type_::TITLE).color(ink).grow(1.0));
    let mut below = None;
    match kind {
        Kind::Toggle => {
            let on = s.cfg[key] == true;
            top = top.child(Switch::new(on).label(title.to_string()).hide_label().on_toggle(move |s: &mut App| {
                let v = s.cfg[key] != true;
                s.set(key, v.into());
            }).build(k));
        }
        Kind::Slider { lo, hi, step, fmt } => {
            let v = s.num(key);
            top = top.child(text(show(v, fmt)).font(type_::TITLE).color(hex(c[ACCENT])));
            let int = matches!(fmt, Fmt::Int | Fmt::Frames);
            below = Some(Slider::new(format!("{key}-slider"), v as f32).range(lo..=hi).step(step).label(title.to_string()).hide_label().fill()
                .on_change(move |s: &mut App, v: f32, _| {
                    let v = (v / step).round() * step;
                    s.set(key, if int { json!(v.round() as i64) } else { json!((v as f64 * 10000.0).round() / 10000.0) });
                }).build(k));
        }
        Kind::Choice(opts) => {
            let labels: Vec<&str> = opts.iter().map(|o| o.1).collect();
            let cur = opts.iter().position(|o| serde_json::from_str::<Value>(o.0).ok().as_ref() == Some(&s.cfg[key]));
            below = Some(SegmentedControl::new(&labels, cur).fit().label(title.to_string()).on_pick(move |s: &mut App, i, _| {
                s.set(key, serde_json::from_str(opts[i].0).unwrap());
            }).build(k));
        }
    }
    let mut r = col().key(key).gap(space::S1).py(space::S3).child(top).child(text(hint.to_string()).font(type_::LABEL).color(muted).wrap());
    if let Some(b) = below { r = r.child(b); }
    if let Some(pic) = art::picture(key, s, p, s.t) { r = r.child(pic.mt(space::S2)); }
    r
}

fn main() {
    #[cfg(windows)]
    rune::set_app_icon_resource(1); // assets/icon.ico, embedded by build.rs
    rune::run(AppSpec { setup: Some(setup), poll: Some(poll), ..AppSpec::new("Motion Studio", (1280.0, 760.0), init, view) });
}

#[cfg(test)]
mod tests {
    #[test]
    fn hides_password() {
        assert_eq!(super::hide_password("rtsp://admin:secret@10.0.0.5:554/s"), "rtsp://admin:•••@10.0.0.5:554/s");
        assert_eq!(super::hide_password("http://10.0.0.5:8080/video"), "http://10.0.0.5:8080/video");
    }

    #[test]
    fn zone_maps_drag_to_picture() {
        // 1920x1080 video in a 1000x1000 stage: picture is 1000x562.5, 218.75 from the top
        let fit = super::fit_rect((1920.0, 1080.0), (1000.0, 1000.0)).unwrap();
        assert!(fit.iter().zip([0.0, 218.75, 1000.0, 562.5]).all(|(a, b)| (a - b).abs() < 0.01), "{fit:?}");
        assert_eq!(super::zone([750.0, 781.25, 250.0, 218.75], fit), Some([0.25, 0.0, 0.75, 1.0]));
        assert_eq!(super::zone([10.0, 300.0, 15.0, 305.0], fit), None, "a click isn't a zone");
        assert_eq!(super::fit_rect((0.0, 0.0), (100.0, 100.0)), None);
    }

    #[test]
    fn presets_are_distinct_and_leave_the_look_alone() {
        use super::*;
        let defaults: Map<String, Value> = serde_json::from_str(DEFAULTS).unwrap();
        for i in 0..PRESETS.len() {
            let p = preset(i);
            assert!(LOOK.iter().all(|k| !p.contains_key(*k)), "{} touches the look", PRESETS[i].0);
            assert!(p.keys().all(|k| defaults.contains_key(k)), "{} has a key Settings doesn't", PRESETS[i].0);
            for j in 0..i { assert_ne!(p, preset(j), "{} = {}", PRESETS[i].0, PRESETS[j].0); }
        }
    }
}
