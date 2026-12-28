use rune::{Env, Runtime};

use super::*;
use crate::path::{Draws, Figure, Plan, Settings};
use crate::progress::{STEPS, Standing};

fn page(width: f32) -> Runtime<State> {
    let mut rt = Runtime::new(State::default(), view, (width, 900.0), Env::new(true, 1.0));
    for _ in 0..3 {
        rt.frame(0.0);
    }
    rt
}

fn paths(rt: &Runtime<State>) -> Vec<String> {
    rt.elements().into_iter().filter(|e| !e.exiting).map(|e| e.path).collect()
}

/// The page's pointers move as the app's does: the same random draws give the same pixels.
#[test]
fn paths_match_the_python() {
    for (n, c) in golden::CASES.iter().enumerate() {
        let figure = match c.figure {
            "circle" => Figure::Circle,
            "triangle" => Figure::Triangle,
            _ => Figure::None,
        };
        let set = Settings { natural: c.natural, curve_std: 0.06, jitter_px: 3.0, spacing_px: 40.0, figure, figure_px: 80.0 };
        let draws = Draws { offsets: c.offsets.to_vec(), bow: c.bow, lean: c.lean, figure_at: 0.5 };
        let plan = Plan::new(c.start, c.target, &set, draws, None).unwrap();
        for (k, want) in c.points.iter().enumerate() {
            let got = plan.at(k as f64 / 40.0);
            assert_eq!([got[0] as i32, got[1] as i32], *want, "case {n}, point {k}");
        }
    }
}

/// The static page keeps one tree and switches styles with `@media`, so it must be one tree.
#[test]
fn every_width_builds_the_same_tree() {
    let narrow = paths(&page(320.0));
    assert!(narrow.len() > 150, "{} elements", narrow.len());
    for w in [360.0, 390.0, 430.0, 560.0, 760.0, 1000.0, 1168.0, 1600.0] {
        let wide = paths(&page(w));
        let only: Vec<_> = wide.iter().filter(|p| !narrow.contains(p)).chain(narrow.iter().filter(|p| !wide.contains(p))).collect();
        assert!(only.is_empty(), "at {w}: {only:?}");
    }
}

/// No part of the page sticks out of a phone's sides.
#[test]
fn nothing_is_wider_than_the_page() {
    for w in [320.0, 360.0, 390.0, 430.0, 560.0, 760.0, 1000.0, 1168.0] {
        let rt = page(w);
        for key in ["hero", "desk-stage", "desk-list", "play-stage", "play-controls", "command", "gui", "bench-stage", "bench-side", "see-stage", "see-side", "stop-stage", "ask-stage", "ask-side", "planned", "steps", "linkedin", "contact-actions", "footer", "made", "nav", "footer-links"] {
            let r = rt.presented(key).unwrap_or_else(|| panic!("{key} is missing")).0;
            assert!(r[0] >= -0.5 && r[0] + r[2] <= w + 0.5, "{key} at {w}: {r:?}");
        }
    }
}

#[test]
fn progress_agrees_with_the_readme() {
    let readme = include_str!("../../README.md");
    let chart = readme.split("## Progress").nth(1).and_then(|s| s.split("```").nth(1)).expect("the README has a progress chart");
    for step in STEPS {
        let class = match step.standing {
            Standing::Built => "done",
            Standing::Partly => "doing",
            Standing::ToCome => "todo",
        };
        let chart = chart.replace("<br/>", " ");
        assert!(chart.contains(&format!("[\"{}\"]:::{class}", step.name)), "{} is no longer {class} in the README", step.name);
    }
}

/// Every demo plays through, at a phone's width and a wide one.
#[test]
fn the_demos_play_to_the_end() {
    for w in [390.0, 1280.0] {
        let mut state = State::default();
        for p in [&mut state.desk.player, &mut state.play.player, &mut state.bench.player, &mut state.see.player, &mut state.stop.player, &mut state.ask.player] {
            p.visible = true;
        }
        let mut rt = Runtime::new(state, view, (w, 900.0), Env::new(true, 1.0));
        rt.frame(0.0);
        for _ in 0..330 {
            for p in [&mut rt.state.desk.player, &mut rt.state.bench.player, &mut rt.state.stop.player] {
                p.t += 0.1;
            }
            for _ in 0..6 {
                rt.state.play.tick(0.1 / 6.0);
                rt.state.ask.tick(0.1 / 6.0);
            }
            rt.invalidate();
            rt.frame(0.1);
        }
        assert!(rt.state.bench.player.t > 30.0 && rt.presented("bench-stage").is_some());
    }
}

#[test]
fn the_download_button_says_not_yet() {
    let mut rt = page(1280.0);
    let (x, y) = rt.find("download").unwrap();
    rt.pointer_down(x, y);
    rt.pointer_up(x, y);
    rt.frame(1.0 / 60.0);
    assert!(rt.state.asked_download);
}

/// The metal letters are drawn from outlines made beforehand, so they must say what the page says.
#[test]
fn headings_have_their_outlines() {
    let tool = include_str!("../tools/outlines.py");
    for h in [&outlines::HERO, &outlines::DESK, &outlines::PLAY, &outlines::PROOF, &outlines::WINDOW, &outlines::SEE, &outlines::STOP, &outlines::ASK, &outlines::PROGRESS, &outlines::CONTACT] {
        assert!(tool.contains(&format!("\"{}\"", h.text.replace('\n', "\\n"))), "run tools/outlines.py again: {}", h.text);
        let letters = h.text.chars().filter(|c| *c != '\n').count();
        assert_eq!(h.rows.iter().map(|r| r.glyphs.len()).sum::<usize>(), letters);
    }
}
