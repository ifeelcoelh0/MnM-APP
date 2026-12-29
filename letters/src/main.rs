//! Reads rows of the game's chat for the app, over its standard input and output.
//!
//! Request: width, height and number of rows, then for each row its top, its bottom and whether an
//! edge of the window may cut it (32-bit integers), then the brightest channel of each pixel.
//! Answer: its length (32-bit integer), then the size of the text, or 0 while it is not known, and one
//! line for each row: `=` and what it says, or nothing if the letters do not explain all of it.
//! A row is never guessed: what is not read here is left for another program.

mod font;
mod read;
mod size;

use std::io::{self, Read, Write};

use font::Font;
use read::{Picture, Position, Reader, Reading};
use size::{SIZES, measure};

/// No brighter than this is background, as in [`read`].
const BLACK: u8 = 16;
/// Lines of pixels above the text in each picture, and columns before it.
const ABOVE: usize = 4;
const BEFORE: usize = 5;
/// Long enough to show the size of the text exactly.
const LONG: usize = 150;
/// Lines of one window start at the same place, give or take a fraction of a pixel.
const STARTS: usize = 4;
/// After so many rows in a row that do not fit, the size is measured again.
const DOUBT: u32 = 5;
/// Measuring takes about half a second. After so many tries in vain, it is
/// tried only now and then: the window may show something that is no chat.
const PATIENCE: u32 = 12;
const RARELY: u32 = 40;
/// A window larger than any screen is a broken request.
const LARGEST: usize = 20_000;

struct Row {
    top: usize,
    bottom: usize,
    at_edge: bool,
}

/// A row cut out of the window.
struct Cut {
    picture: Picture,
    /// The window's column at the left of the picture.
    left: f32,
    /// Columns from the first to the last with text.
    long: usize,
    at_edge: bool,
}

impl Cut {
    fn new(pixels: &[u8], width: usize, row: &Row) -> Option<Cut> {
        let lit = |x: &usize| (row.top..row.bottom).any(|y| pixels[y * width + x] > BLACK);
        let (first, last) = ((0..width).find(lit)?, (0..width).rfind(lit)?);
        let across = BEFORE + width - first;
        let mut part = vec![0; across * (row.bottom - row.top + 2 * ABOVE)];
        for (y, to) in part.chunks_exact_mut(across).enumerate() {
            let from = (row.top + y).checked_sub(ABOVE).and_then(|y| pixels.chunks_exact(width).nth(y));
            if let Some(from) = from {
                to[BEFORE..].copy_from_slice(&from[first..]);
            }
        }
        let picture = Picture::new(&part, across)?;
        Some(Cut { picture, left: first as f32 - BEFORE as f32, long: last + 1 - first, at_edge: row.at_edge })
    }

    /// An edge can hide what tells a comma from a full stop, so less is accepted there.
    fn explained(&self, reading: &Reading) -> bool {
        if self.at_edge { reading.is_certain() } else { reading.is_sure() }
    }
}

/// The letters at the size of the text, and drawn in another way that suits a few lines better.
struct Sized {
    size: f32,
    readers: Vec<Reader>,
}

impl Sized {
    fn new(font: &Font, size: f32) -> Sized {
        let fonts = std::iter::once(font.scaled(size)).chain(font.drawn_anew(size));
        Sized { size, readers: fonts.map(Reader::new).collect() }
    }
}

struct Window {
    font: Font,
    sized: Option<Sized>,
    starts: Vec<f32>,
    misses: u32,
    in_vain: u32,
}

impl Window {
    fn read(&mut self, pixels: &[u8], width: usize, rows: &[Row]) -> Vec<Option<String>> {
        let cuts: Vec<Option<Cut>> = rows.iter().map(|row| Cut::new(pixels, width, row)).collect();
        let mut lines: Vec<Option<String>> = cuts.iter().map(|cut| self.line(cut.as_ref()?)).collect();
        let unread = |lines: &[Option<String>]| -> Vec<usize> {
            (0..rows.len()).filter(|&row| lines[row].is_none() && cuts[row].is_some()).collect()
        };
        if (self.sized.is_none() || self.misses >= DOUBT)
            && self.find_size(&unread(&lines).iter().filter_map(|&row| cuts[row].as_ref()).collect::<Vec<_>>())
        {
            for row in unread(&lines) {
                lines[row] = cuts[row].as_ref().and_then(|cut| self.line(cut));
            }
        }
        lines
    }

    fn line(&mut self, cut: &Cut) -> Option<String> {
        let sized = self.sized.as_ref()?;
        let known: Vec<f32> =
            self.starts.iter().map(|start| start - cut.left).filter(|start| *start >= 0.0 && *start < 12.0).collect();
        // Where a line may start: letters begin up to two pixels after the pen, some a little before it.
        let anywhere: Vec<f32> = (-8..=5).map(|step| BEFORE as f32 + step as f32 / 4.0).collect();
        let near = |starts: &[f32], thorough: bool| {
            sized.readers.iter().filter(|_| !starts.is_empty()).find_map(|reader| {
                let places = reader.places_from(starts);
                let reading =
                    if thorough { reader.read_near(&cut.picture, &places) } else { reader.try_near(&cut.picture, &places) };
                Some(reading).filter(|reading| cut.explained(reading))
            })
        };
        // While the size is in doubt, trying harder is in vain.
        let thorough = self.misses < DOUBT;
        match near(&known, false).or_else(|| near(&anywhere, thorough)) {
            Some(reading) => {
                (self.misses, self.in_vain) = (0, 0);
                self.start_at(reading.position, cut.left);
                Some(reading.text)
            }
            None => {
                self.misses += u32::from(!cut.at_edge && cut.long >= LONG);
                None
            }
        }
    }

    fn start_at(&mut self, place: Position, left: f32) {
        let start = place.start + left;
        self.starts.retain(|other| (other - start).abs() > 0.1);
        self.starts.insert(0, start);
        self.starts.truncate(STARTS);
    }

    /// Measures the text with one of these rows, so that a reading never waits long. Not every row
    /// shows its size: the next readings go on with others.
    fn find_size(&mut self, cuts: &[&Cut]) -> bool {
        let cuts: Vec<_> = cuts.iter().filter(|cut| cut.long >= LONG && !cut.at_edge).collect();
        let first = self.in_vain as usize;
        if let Some(cut) = cuts.get(first % cuts.len().max(1)) {
            self.in_vain += 1;
            if self.in_vain > PATIENCE && !self.in_vain.is_multiple_of(RARELY) {
                return false;
            }
            // In smaller text one digit can look like another: it is not read at all.
            if let Some((size, reading)) = measure(&self.font, &cut.picture).filter(|(size, _)| SIZES.contains(size)) {
                (self.misses, self.in_vain) = (0, 0);
                self.starts.clear();
                self.start_at(reading.position, cut.left);
                self.sized = Some(Sized::new(&self.font, size));
                return true;
            }
        }
        false
    }
}

fn number(from: &mut impl Read) -> io::Result<usize> {
    let mut bytes = [0; 4];
    from.read_exact(&mut bytes)?;
    Ok(u32::from_le_bytes(bytes) as usize)
}

fn main() -> io::Result<()> {
    let (mut requests, mut answers) = (io::stdin().lock(), io::stdout().lock());
    let mut window = Window { font: Font::game(), sized: None, starts: Vec::new(), misses: 0, in_vain: 0 };
    loop {
        let Ok(width) = number(&mut requests) else { return Ok(()) }; // the app closed
        let (height, count) = (number(&mut requests)?, number(&mut requests)?);
        if width == 0 || width.max(height).max(count) > LARGEST {
            return Err(io::ErrorKind::InvalidData.into());
        }
        let mut rows = Vec::with_capacity(count);
        for _ in 0..count {
            let (top, bottom, edge) = (number(&mut requests)?, number(&mut requests)?, number(&mut requests)?);
            if top >= bottom || bottom > height {
                return Err(io::ErrorKind::InvalidData.into());
            }
            rows.push(Row { top, bottom, at_edge: edge != 0 });
        }
        let mut pixels = vec![0; width * height];
        requests.read_exact(&mut pixels)?;
        let lines = window.read(&pixels, width, &rows);
        let mut answer = format!("{:.4}", window.sized.as_ref().map_or(0.0, |sized| sized.size));
        for line in lines {
            answer.push('\n');
            if let Some(line) = line {
                answer.push('=');
                answer.push_str(&line);
            }
        }
        answers.write_all(&(answer.len() as u32).to_le_bytes())?;
        answers.write_all(answer.as_bytes())?;
        answers.flush()?;
    }
}
