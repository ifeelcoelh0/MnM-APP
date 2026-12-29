//! Finding the size of a text from a line of it that nobody has read yet.

use std::ops::RangeInclusive;

use crate::font::{FINE, Font, NODES_X, NODES_Y, Outlines};
use crate::read::{Cut, Picture, Position, ROWS, Reader, Reading};

/// The sizes that can be read, as shares of the font's own. The smallest one with recordings is 0.731. At
/// 0.627, a wrong digit can fit as well as the right one. The largest letters just have room in their box.
pub const SIZES: RangeInclusive<f32> = 0.72..=1.5;
/// The search also finds smaller text, so that the user can be told.
const SMALLEST: f32 = 0.5;
/// The steps between the rough sizes.
const STEP: f32 = 1.02;
/// The columns that are read at each rough size.
const FIRST: usize = 30;
/// How many of the rough sizes are followed.
const FOLLOWED: usize = 6;
/// The text begins within so many columns.
const MARGIN: f32 = 12.0;
/// Covered this much, a column counts as part of the line. The learned shapes have faint specks
/// beside the letters.
const LIT: f32 = 0.2;
/// Covered this much, a row does.
const LIT_ROW: f32 = 0.06;

/// The beginning of a line, as it was read at some size.
struct Line {
    size: f32,
    at: Position,
    text: String,
    cost: f32,
}

/// The size of a line as a share of the font's own, and what it says. Text below [`SIZES`] is measured too,
/// but its digits must not be trusted.
///
/// Its beginning is read at rough sizes. The best of them are followed: the further a line is
/// read, the more exactly it shows its size, and the more exact the size, the further it can be
/// read. A wrong size does not fit in the end. The picture has to begin a few pixels before the
/// text. This takes far longer than reading does.
pub fn measure(font: &Font, picture: &Picture) -> Option<(f32, Reading)> {
    let column = |column: &[f32; ROWS]| column.iter().copied().fold(0.0, f32::max);
    let ink = picture.cover.as_chunks::<ROWS>().0.iter().map(column).position(|cover| cover > LIT)? as f32;
    if ink > MARGIN {
        return None;
    }
    let rows = |y: &usize| picture.cover[*y..].iter().step_by(ROWS).any(|&cover| cover > LIT_ROW);
    let (top, bottom) = ((0..ROWS).find(rows)? as f32, (0..ROWS).rfind(rows)? as f32 + 1.0);

    // Nearly every line has a letter as high as a d, and many have one that goes as low as a p.
    let rows = |char: char| {
        let shape = font.shape(font.index(char).unwrap_or(0));
        let lit = |y: &usize| shape[y * NODES_X..][..NODES_X].iter().any(|&value| value > LIT);
        ((0..NODES_Y).find(lit).unwrap_or(0) as f32, (0..NODES_Y).rfind(lit).unwrap_or(0) as f32)
    };
    let high_and_low = (rows('d').0 / FINE as f32, rows('p').1 / FINE as f32);
    let outlines = Outlines::new(font);
    let sizes = std::iter::successors(Some(SMALLEST), |size| Some(size * STEP));
    let sizes = sizes.take_while(|size| size <= SIZES.end());
    let mut lines: Vec<Line> =
        sizes.filter_map(|size| begin(&outlines, high_and_low, picture, size, ink, (top, bottom))).collect();
    lines.sort_by(|a, b| a.cost.total_cmp(&b.cost));
    lines.truncate(FOLLOWED);
    lines.into_iter().filter_map(|line| follow(&outlines, picture, line)).find(|(_, reading)| reading.is_certain())
}

/// Reads the first letters at a rough size. None if the text is too high or too low for it.
fn begin(
    font: &Outlines,
    (above, below): (f32, f32),
    picture: &Picture,
    size: f32,
    ink: f32,
    (top, bottom): (f32, f32),
) -> Option<Line> {
    let (above, below) = (above * size, below * size);
    let (high, most) = (bottom - top, below - above);
    if high > most + 2.2 || high < 0.68 * most {
        return None;
    }
    let reader = Reader::new(font.scaled(size));
    // Letters start up to two pixels after the pen, and some a little before it.
    let starts = (-4..=2).map(|step| ink + step as f32 / 2.0);
    let tops = (-2..=1).map(|step| top - above + step as f32 / 2.0);
    let places = tops.flat_map(|top| starts.clone().map(move |start| Position { start, top, gain: 1.0 }));
    let cut = &mut Cut::default();
    let mut tries: Vec<_> = places.map(|at| reader.begin(cut, picture, at, 14, 2)).collect();
    tries.sort_by(|a, b| a.cost.total_cmp(&b.cost));
    let further = tries.iter().take(3).map(|first| reader.begin(cut, picture, first.at, FIRST, 3));
    let best = further.min_by(|a, b| a.cost.total_cmp(&b.cost))?;
    Some(Line { size, at: best.at, text: reader.text(&best.glyphs), cost: best.cost })
}

/// Reads on to the end of the line, and makes the size more exact on the way.
fn follow(font: &Outlines, picture: &Picture, mut line: Line) -> Option<(f32, Reading)> {
    let cut = &mut Cut::default();
    let mut width = FIRST.min(picture.width);
    // How far off the size may be.
    let mut reach = line.size * (STEP - 1.0);
    loop {
        adjust(font, picture, &mut line, width, 2, reach / 2.0)?;
        adjust(font, picture, &mut line, width, 2, reach / 4.0)?;
        if width == picture.width {
            break;
        }
        width = (2 * width).min(picture.width);
        // About a third of a pixel at the end of what is read next.
        reach = (0.35 * line.size / width as f32).max(0.0002);
        let reader = Reader::new(font.scaled(line.size));
        if width < picture.width {
            line.text = reader.text(&reader.begin(cut, picture, line.at, width, 4).glyphs);
        } else {
            let reading = reader.read_near(picture, &[line.at]);
            (line.text, line.at) = (reading.text, reading.position);
        }
    }
    let pixel = line.size / picture.width as f32;
    adjust(font, picture, &mut line, width, 5, 0.12 * pixel)?;
    adjust(font, picture, &mut line, width, 3, 0.03 * pixel)?;
    // Read once more at exactly that size, it has to say the same.
    let reading = Reader::new(font.scaled(line.size)).read_near(picture, &[line.at]);
    (reading.text == line.text).then_some((line.size, reading))
}

/// Tries sizes around the line's, so many `step`s to each side, and keeps the one at which its
/// letters fit best.
fn adjust(font: &Outlines, picture: &Picture, line: &mut Line, width: usize, steps: i32, step: f32) -> Option<()> {
    let own = font.only(&line.text);
    let glyphs =
        Reader::new(own.scaled(line.size)).glyphs(&line.text).filter(|glyphs| !glyphs.is_empty())?;
    let cut = &mut Cut::default();
    let tries = (-steps..=steps).map(|number| {
        let size = line.size + number as f32 * step;
        let reader = Reader::new(own.scaled(size));
        let at = reader.refine(cut, picture, &glyphs, line.at, width);
        (reader.error(cut, picture, &glyphs, at, width), size, at)
    });
    (_, line.size, line.at) = tries.min_by(|a, b| a.0.total_cmp(&b.0))?;
    Some(())
}
