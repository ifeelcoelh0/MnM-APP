//! Reading a row: finding the letters that, drawn with the font, give the same picture.

use crate::font::{BOX_H, BOX_W, FINE, Font, LEFT, NODES_X, Place, linear};

/// Pixel rows of every picture. A row of text with the black around it has fewer.
pub const ROWS: usize = 32;
/// No brighter than this is background.
const BLACK: u8 = 16;

/// How much of each pixel text covers, column by column, as a share of the fullest one.
#[derive(Clone, Debug, PartialEq)]
pub struct Picture {
    pub width: usize,
    pub cover: Vec<f32>,
}

impl Picture {
    /// From the brightest channel of each pixel. The text's top should be about four rows
    /// down. None if there is no text.
    pub fn new(pixels: &[u8], width: usize) -> Option<Picture> {
        let text = |x: usize| pixels[x..].iter().step_by(width).any(|&value| value > BLACK);
        let end = (0..width).rev().find(|&x| text(x))? + 1;
        let peak = linear(f32::from(*pixels.iter().max()?) / 255.0);
        let mut cover = vec![0.0; (end + 2) * ROWS];
        for (y, row) in pixels.chunks_exact(width).enumerate().take(ROWS) {
            for (x, &value) in row[..end].iter().enumerate() {
                if value > BLACK {
                    cover[x * ROWS + y] = linear(f32::from(value) / 255.0) / peak;
                }
            }
        }
        Some(Picture { width: end + 2, cover })
    }

    fn column(&self, x: i32) -> &[f32] {
        const EMPTY: [f32; ROWS] = [0.0; ROWS];
        match usize::try_from(x) {
            Ok(x) if x < self.width => &self.cover[x * ROWS..(x + 1) * ROWS],
            _ => &EMPTY,
        }
    }
}

/// Adds up a column in steps that the processor can do eight at a time.
#[inline(always)]
fn sum(column: &[f32; ROWS], of: impl Fn(f32) -> f32) -> f32 {
    let mut sums = [0.0f32; 8];
    for part in column.as_chunks::<8>().0 {
        for (sum, &value) in sums.iter_mut().zip(part) {
            *sum += of(value);
        }
    }
    sums.iter().sum()
}

/// Where and how brightly a line is drawn.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Position {
    /// The pen's place before the first letter, and the top of the letters' boxes.
    pub start: f32,
    pub top: f32,
    pub gain: f32,
}

/// What a picture says, and how well the font explains it.
#[derive(Clone, Debug, PartialEq)]
pub struct Reading {
    pub text: String,
    /// The difference between the picture and the same text drawn with the font: the root
    /// mean square over the pixels with text. Around 0.02 is as good as it gets.
    pub error: f32,
    /// The largest such difference in any stretch of about one letter.
    pub worst: f32,
    /// The largest `worst` with which the letters can still be right.
    pub limit: f32,
    pub position: Position,
}

impl Reading {
    /// Whether the letters explain the whole picture. If not, something else has to read it.
    pub fn is_sure(&self) -> bool {
        self.error <= FITS && self.worst <= self.limit
    }

    /// Whether the picture can hold no other text. A text that was only compared with it, and
    /// not found as the best of all, needs this: with one letter wrong, `worst` is over 0.15.
    pub fn is_certain(&self) -> bool {
        self.error <= FITS && self.worst <= 0.12
    }
}

/// The largest `Reading::error` of a picture that the letters explain. The smallest text comes
/// close to it even when it is read right, as the font was learned from larger text.
const FITS: f32 = 0.07;
/// The largest `Reading::worst`. In smaller text than `SMALL`, digits are more alike: a wrong one came as
/// close as 0.201 there, and the right ones stayed below 0.16. Rare letters in larger text need more.
const WORST: f32 = 0.2;
const WORST_IN_SMALL: f32 = 0.17;
const SMALL: f32 = 0.8;
/// The columns of about one letter, for `Reading::worst`.
const STRETCH: usize = 7;

/// The font at one height, column by column. This is about a megabyte, so one is kept while a line is
/// read, and drawn anew for each height that is tried.
#[derive(Default)]
pub(crate) struct Cut {
    /// `NODES_X` columns of `ROWS` for each letter.
    columns: Vec<f32>,
    /// Without what the game does not draw of the letters.
    framed: bool,
}

/// A beginning of the line, and what is left of the picture after drawing it.
struct Path {
    /// Of the columns that no later letter can touch.
    cost: f32,
    pen: f32,
    /// The glyph, or None for a space, and the path before it.
    glyph: Option<usize>,
    before: usize,
    /// The first column that a letter drawn at the pen can touch, and the ones after it.
    first: i32,
    left: Vec<f32>,
}

/// One that has not been drawn yet.
#[derive(Clone, Copy)]
struct Candidate {
    cost: f32,
    /// The same with what was drawn where the picture has nothing.
    rank: f32,
    pen: f32,
    glyph: Option<usize>,
    before: usize,
}

/// How much more a path may cost than the best one among the last `RECENT` columns.
const BEHIND: f32 = 1.5;
/// How much more it may cost when `BEHIND` did not give a good reading.
const FAR_BEHIND: f32 = 10.0;
const RECENT: usize = 12;

/// The first letters of a line at one position.
pub(crate) struct Try {
    pub(crate) cost: f32,
    pub(crate) at: Position,
    pub(crate) glyphs: Vec<Option<usize>>,
}

/// Reads pictures of single lines with one font.
pub struct Reader {
    font: Font,
    /// The nodes across that each letter uses.
    extents: Vec<(usize, usize)>,
    pub settings: Settings,
}

/// Where a reader looks for a line, and how thoroughly.
#[derive(Clone, Debug)]
pub struct Settings {
    /// How many beginnings are followed at once.
    pub beam: usize,
    /// What a letter costs, so that it is not added for nothing.
    pub letter_cost: f32,
    /// The heights to try.
    pub tops: (f32, f32),
}

impl Reader {
    pub fn new(font: Font) -> Reader {
        let extents = (0..font.chars.len()).map(|glyph| {
            let shape = font.shape(glyph);
            let used = |x: &usize| shape[*x..].iter().step_by(NODES_X).any(|value| value.abs() > 0.02);
            let first = (0..NODES_X).find(used).unwrap_or(0);
            (first, (0..NODES_X).rev().find(used).map_or(first, |last| last + 1))
        });
        let extents = extents.collect();
        let settings = Settings { beam: 8, letter_cost: 0.02, tops: (0.0, 4.0) };
        Reader { font, extents, settings }
    }

    /// Whether the next letter can still touch nearly all of this one.
    fn is_narrow(&self, glyph: Option<usize>) -> bool {
        glyph.is_some_and(|glyph| self.font.advances[glyph] < LEFT as f32 + 1.0)
    }

    /// Draws the letters as they are with their box at `top`.
    fn draw(&self, cut: &mut Cut, top: f32) {
        self.draw_some(cut, top, true, |_| true);
    }

    /// The same for the `wanted` letters. What is in the cut for the others means nothing.
    fn draw_some(&self, cut: &mut Cut, top: f32, framed: bool, wanted: impl Fn(usize) -> bool) {
        const LETTER: usize = NODES_X * ROWS;
        let count = self.font.chars.len();
        cut.framed = framed;
        cut.columns.resize(count * LETTER, 0.0);
        let place = Place::new(0.0, top);
        for glyph in (0..count).filter(|&glyph| wanted(glyph)) {
            let (shape, frame) = (self.font.shape(glyph), self.font.frame(glyph));
            let columns = &mut cut.columns[glyph * LETTER..][..LETTER];
            columns.fill(0.0);
            for y in (-place.y).max(0)..(BOX_H as i32 - 1).min(ROWS as i32 - place.y) {
                if framed && !frame.has_row((place.y + y) as f32 - top) {
                    continue;
                }
                let node = (place.node_y + y * FINE as i32) as usize * NODES_X;
                for x in self.extents[glyph].0..self.extents[glyph].1 {
                    columns[x * ROWS + (place.y + y) as usize] =
                        shape[node + x] * place.down[0] + shape[node + NODES_X + x] * place.down[1];
                }
            }
        }
    }

    /// Calls `with` for each column that a letter at `pen` touches, with that column's
    /// number within the box, and the two columns of the cut it is made of.
    #[inline(always)]
    fn each_column(&self, cut: &Cut, glyph: usize, pen: f32, mut with: impl FnMut(usize, [&[f32; ROWS]; 2], [f32; 2])) {
        let place = Place::new(pen, 0.0);
        let (from, to) = self.extents[glyph];
        let base = glyph * NODES_X;
        let frame = self.font.frame(glyph);
        let left = place.x as f32 - (pen - LEFT as f32);
        for x in 0..BOX_W - 1 {
            if cut.framed && !frame.has_column(left + x as f32) {
                continue;
            }
            let node = place.node_x as usize + x * FINE;
            if node + 1 < from {
                continue;
            }
            if node >= to {
                break;
            }
            let column = |node: usize| cut.columns[(base + node) * ROWS..].first_chunk::<ROWS>().unwrap();
            with(x, [column(node), column(node + 1)], place.across);
        }
    }

    /// What a path costs after one more letter, without keeping the picture. None as soon as
    /// that is more than `limit`.
    fn try_letter(&self, cut: &Cut, gain: f32, path: &Path, glyph: usize, limit: f32) -> Option<(f32, f32)> {
        let pen = path.pen + self.font.advances[glyph];
        let done = ((pen - LEFT as f32).ceil() as i32 - path.first).clamp(0, BOX_W as i32) as usize;
        let place = Place::new(path.pen, 0.0);
        let (from, to) = self.extents[glyph];
        let columns = &cut.columns[glyph * NODES_X * ROWS..(glyph + 1) * NODES_X * ROWS];
        let (p, q) = (place.across[0] * gain, place.across[1] * gain);
        let mut cost = path.cost + self.settings.letter_cost;
        let mut below = 0.0;
        let frame = self.font.frame(glyph);
        let shift = place.x as f32 - (path.pen - LEFT as f32);
        for x in 0..BOX_W {
            let left = path.left[x * ROWS..].first_chunk::<ROWS>().unwrap();
            let node = place.node_x as usize + x * FINE;
            if node + 1 < from || node >= to || node + 1 >= NODES_X || !frame.has_column(shift + x as f32) {
                if x < done {
                    cost += sum(left, |rest| rest * rest);
                } else {
                    below += sum(left, |rest| if rest < 0.0 { rest * rest } else { 0.0 });
                }
            } else {
                let a = columns[node * ROWS..].first_chunk::<ROWS>().unwrap();
                let b = columns[(node + 1) * ROWS..].first_chunk::<ROWS>().unwrap();
                let rest: [f32; ROWS] = std::array::from_fn(|y| left[y] - p * a[y] - q * b[y]);
                if x < done {
                    cost += sum(&rest, |rest| rest * rest);
                } else {
                    below += sum(&rest, |rest| if rest < 0.0 { rest * rest } else { 0.0 });
                }
            }
            if cost + below > limit {
                return None;
            }
        }
        Some((cost, cost + below))
    }

    /// Draws a candidate's letter.
    fn follow(&self, cut: &Cut, gain: f32, picture: &Picture, paths: &[Path], next: &Candidate) -> Path {
        let path = &paths[next.before];
        let mut left = path.left.clone();
        if let Some(glyph) = next.glyph {
            self.each_column(cut, glyph, path.pen, |x, [a, b], [p, q]| {
                let left = left[x * ROWS..].first_chunk_mut::<ROWS>().unwrap();
                for y in 0..ROWS {
                    left[y] -= gain * (p * a[y] + q * b[y]);
                }
            });
        }
        let first = (next.pen - LEFT as f32).ceil() as i32;
        let moved = ((first - path.first).max(0) as usize).min(BOX_W);
        left.copy_within(moved * ROWS.., 0);
        for x in BOX_W - moved..BOX_W {
            left[x * ROWS..(x + 1) * ROWS].copy_from_slice(picture.column(first + x as i32));
        }
        let Candidate { cost, pen, glyph, before, .. } = *next;
        Path { cost, pen, glyph, before, first, left }
    }

    /// The letters that give the picture best, up to column `limit`, and what is left over.
    fn decode(
        &self,
        cut: &Cut,
        picture: &Picture,
        at: Position,
        limit: usize,
        beam: usize,
        behind: f32,
    ) -> (Vec<Option<usize>>, f32) {
        // What is left if nothing more is drawn after a column.
        let mut rest = vec![0.0; picture.width + 1];
        for x in (0..picture.width).rev() {
            rest[x] = rest[x + 1] + picture.column(x as i32).iter().map(|value| value * value).sum::<f32>();
        }
        let rest_from = |x: i32| rest[(x.max(0) as usize).min(picture.width)];
        let first = (at.start - LEFT as f32).ceil() as i32;
        let left = (0..BOX_W).flat_map(|x| picture.column(first + x as i32)).copied().collect();
        let mut paths = vec![Path { cost: 0.0, pen: at.start, glyph: None, before: usize::MAX, first, left }];
        // Candidates by the pixel their pen is in.
        let mut waiting: Vec<Vec<Candidate>> = vec![Vec::new(); limit + 2 * BOX_W];
        let mut best = (f32::MAX, 0);
        let mut now = vec![0];
        let mut column = at.start.max(0.0) as usize;
        // The lowest cost of the paths at each column.
        let mut lowest = vec![f32::MAX; waiting.len()];
        loop {
            lowest[column] = now.iter().map(|&number: &usize| paths[number].cost).fold(f32::MAX, f32::min);
            let recent = lowest[column.saturating_sub(RECENT)..=column].iter().copied().fold(f32::MAX, f32::min);
            // Paths far behind another one do not catch up.
            let allowed = (recent + behind).min(best.0);
            for &number in &now {
                let path = &paths[number];
                // As if the line ended here.
                let end = path.cost
                    + path.left.iter().map(|rest| rest * rest).sum::<f32>()
                    + rest_from(path.first + BOX_W as i32);
                if end < best.0 && path.glyph.is_some() {
                    best = (end, number);
                }
                let mut add = |cost: f32, rank: f32, pen: f32, glyph: Option<usize>| {
                    let column = (pen.max(0.0) as usize).max(column + 1).min(waiting.len() - 1);
                    waiting[column].push(Candidate { cost, rank, pen, glyph, before: number });
                };
                // A letter without a shape would fit anywhere.
                for glyph in (0..self.font.chars.len()).filter(|&glyph| self.extents[glyph].1 > self.extents[glyph].0) {
                    if let Some((cost, rank)) = self.try_letter(cut, at.gain, path, glyph, allowed) {
                        add(cost, rank, path.pen + self.font.advances[glyph], Some(glyph));
                    }
                }
                if path.glyph.is_some() {
                    let pen = path.pen + self.font.space;
                    let done = ((pen - LEFT as f32).ceil() as i32 - path.first).max(0) as usize * ROWS;
                    let cost = path.cost + path.left[..done].iter().map(|rest| rest * rest).sum::<f32>();
                    let below = path.left[done..].iter().map(|rest| rest.min(0.0) * rest.min(0.0));
                    add(cost, cost + below.sum::<f32>(), pen, None);
                }
            }
            column += 1;
            while column < limit && waiting[column].is_empty() {
                column += 1;
            }
            if column >= limit {
                break;
            }
            let mut candidates = std::mem::take(&mut waiting[column]);
            candidates.sort_unstable_by(|a, b| a.rank.total_cmp(&b.rank));
            now.clear();
            let mut places = 0;
            for next in candidates {
                // Nothing that already costs more than another way to the end can win.
                if places == beam || next.rank > best.0 {
                    break;
                }
                // Two paths to the same place go on in the same way. But of a narrow letter hardly
                // anything was compared yet, and a full stop would always win over a colon.
                let same_place = |other: usize| {
                    (paths[other].pen - next.pen).abs() < 0.05 && paths[other].glyph.is_none() == next.glyph.is_none()
                };
                let same = |other: usize| {
                    let (one, two) = (paths[other].glyph, next.glyph);
                    same_place(other) && (one == two || !self.is_narrow(one) || !self.is_narrow(two))
                };
                if now.iter().any(|&other| same(other)) {
                    continue;
                }
                // Such letters must not push out the paths to other places.
                places += usize::from(!now.iter().any(|&other| same_place(other)));
                let path = self.follow(cut, at.gain, picture, &paths, &next);
                paths.push(path);
                now.push(paths.len() - 1);
            }
        }
        let mut number = best.1;
        if limit < picture.width {
            // Only a part was read: the best path that came past its end.
            let past = waiting.iter().flatten().min_by(|a, b| a.rank.total_cmp(&b.rank));
            if let Some(past) = past {
                let mut glyphs = self.trace(&paths, past.before);
                glyphs.push(past.glyph);
                return (glyphs, past.rank);
            }
            number = best.1;
        }
        (self.trace(&paths, number), best.0)
    }

    fn trace(&self, paths: &[Path], mut number: usize) -> Vec<Option<usize>> {
        let mut glyphs = Vec::new();
        while paths[number].before != usize::MAX {
            glyphs.push(paths[number].glyph);
            number = paths[number].before;
        }
        glyphs.reverse();
        glyphs
    }

    /// What is left of the picture's first `width` columns: what each column leaves over,
    /// and the best gain.
    fn compare(
        &self,
        cut: &mut Cut,
        picture: &Picture,
        glyphs: &[Option<usize>],
        at: Position,
        width: usize,
    ) -> (Vec<f32>, f32) {
        self.compare_with(cut, picture, glyphs, at, width, true)
    }

    /// The same, also with those parts of the letters that the game does not draw, if not `framed`.
    fn compare_with(
        &self,
        cut: &mut Cut,
        picture: &Picture,
        glyphs: &[Option<usize>],
        at: Position,
        width: usize,
        framed: bool,
    ) -> (Vec<f32>, f32) {
        let mut used = vec![false; self.font.chars.len()];
        glyphs.iter().flatten().for_each(|&glyph| used[glyph] = true);
        self.draw_some(cut, at.top, framed, |glyph| used[glyph]);
        let mut drawn = vec![0.0f32; width * ROWS];
        let mut pen = at.start;
        for glyph in glyphs {
            if let Some(glyph) = *glyph {
                let first = (pen - LEFT as f32).ceil() as i32;
                self.each_column(cut, glyph, pen, |x, [a, b], [p, q]| {
                    let x = first + x as i32;
                    if (0..width as i32).contains(&x) {
                        let to = &mut drawn[x as usize * ROWS..][..ROWS];
                        (0..ROWS).for_each(|y| to[y] += p * a[y] + q * b[y]);
                    }
                });
            }
            pen += self.advance(*glyph);
        }
        let given = &picture.cover[..width * ROWS];
        let product: f32 = given.iter().zip(&drawn).map(|(a, b)| a * b).sum();
        let gain = product / drawn.iter().map(|value| value * value).sum::<f32>().max(1e-6);
        let squares = given.as_chunks::<ROWS>().0.iter().zip(drawn.as_chunks::<ROWS>().0.iter());
        let squares = squares.map(|(a, b)| a.iter().zip(b).map(|(a, b)| (a - gain * b) * (a - gain * b)).sum());
        (squares.collect(), gain)
    }

    /// What these letters leave over of the picture's first `width` columns.
    pub(crate) fn error(
        &self,
        cut: &mut Cut,
        picture: &Picture,
        glyphs: &[Option<usize>],
        at: Position,
        width: usize,
    ) -> f32 {
        self.compare(cut, picture, glyphs, at, width.min(picture.width)).0.iter().sum()
    }

    /// Finds where exactly these letters are drawn.
    pub(crate) fn refine(
        &self,
        cut: &mut Cut,
        picture: &Picture,
        glyphs: &[Option<usize>],
        mut at: Position,
        width: usize,
    ) -> Position {
        let width = width.min(picture.width);
        // Where a row or column of the letters comes in or goes, the error jumps, which hides the way to
        // the lowest one.
        let mut error = |start: f32, top: f32| -> f32 {
            self.compare_with(cut, picture, glyphs, Position { start, top, ..at }, width, false).0.iter().sum()
        };
        let lowest = |near: f32, reach: f32, error: &mut dyn FnMut(f32) -> f32| {
            let (low, middle, high) = (error(near - reach), error(near), error(near + reach));
            let bend = low - 2.0 * middle + high;
            let by = if bend > 0.0 { 0.5 * (low - high) / bend } else { (low - high).signum() };
            near + reach * by.clamp(-1.0, 1.0)
        };
        let (mut start, mut top) = (at.start, at.top);
        for reach in [0.15, 0.06] {
            top = lowest(top, reach, &mut |top| error(start, top));
            start = lowest(start, reach, &mut |start| error(start, top));
        }
        (at.start, at.top) = (start, top);
        at.gain = self.compare(cut, picture, glyphs, at, width).1;
        at
    }

    /// Where a line that starts near one of `starts` may be drawn.
    pub fn places_from(&self, starts: &[f32]) -> Vec<Position> {
        let (low, high) = self.settings.tops;
        let steps = ((high - low) * 4.0) as usize;
        let tops = (0..=steps).map(|step| low + step as f32 / 4.0);
        tops.flat_map(|top| starts.iter().map(move |&start| Position { start, top, gain: 1.0 })).collect()
    }

    /// Reads a line that is drawn near one of these places. Looks further where the first try
    /// does not explain all of it.
    pub fn read_near(&self, picture: &Picture, places: &[Position]) -> Reading {
        self.read_with(picture, places, &[(0, BEHIND), (1, BEHIND), (0, FAR_BEHIND), (1, FAR_BEHIND)])
    }

    /// The same with the first try alone, for a line that something else can read as well. Where
    /// that fails, this takes a third of the time.
    pub fn try_near(&self, picture: &Picture, places: &[Position]) -> Reading {
        self.read_with(picture, places, &[(0, BEHIND)])
    }

    /// Each of `ways` is one of the best beginnings, and how far behind the best path others may be.
    fn read_with(&self, picture: &Picture, places: &[Position], ways: &[(usize, f32)]) -> Reading {
        // The height is the same for the whole line: find it with its first letters, and
        // then more exactly with a few more of them.
        let cut = &mut Cut::default();
        let mut tries: Vec<Try> = places.iter().map(|&at| self.begin(cut, picture, at, 14, 2)).collect();
        tries.sort_by(|a, b| a.cost.total_cmp(&b.cost));
        tries.truncate(4);
        let mut tries: Vec<Try> = tries.iter().map(|first| self.begin(cut, picture, first.at, 40, 3)).collect();
        tries.sort_by(|a, b| a.cost.total_cmp(&b.cost));

        let mut finish = |first: &Try, behind: f32| {
            let at = self.refine(cut, picture, &first.glyphs, first.at, 36);
            let width = picture.width + BOX_W;
            self.draw(cut, at.top);
            let (glyphs, _) = self.decode(cut, picture, at, width, self.settings.beam, behind);
            let place = self.refine(cut, picture, &glyphs, at, picture.width);
            let reading = self.judge_with(cut, picture, &glyphs, place);
            self.repair(cut, picture, reading)
        };
        let mut readings = Vec::new();
        for &(first, behind) in ways {
            readings.extend(tries.get(first).map(|first| finish(first, behind)));
            if readings.last().is_some_and(Reading::is_sure) {
                break;
            }
        }
        readings.into_iter().min_by(|a, b| a.error.total_cmp(&b.error)).expect("there is a place to try")
    }

    /// Where a line fits worst, looks for a letter that fits better there.
    ///
    /// The search can take a wrong one: a Q's tail lies under the next letter, and before that
    /// one is drawn, an O can fit as well. In the whole line the right letter shows.
    fn repair(&self, cut: &mut Cut, picture: &Picture, mut best: Reading) -> Reading {
        // With a larger error it is not a matter of a letter or two.
        const HOPELESS: f32 = 0.12;
        /// How much wider or narrower the new letter may be. The rest of the line has to stay.
        const WIDTH: f32 = 1.5;
        for _ in 0..3 {
            if best.is_certain() || best.error > HOPELESS {
                break;
            }
            let Some(glyphs) = self.glyphs(&best.text) else { break };
            let (columns, _) = self.compare(cut, picture, &glyphs, best.position, picture.width);
            let left_over = |from: usize| columns[from..from + STRETCH].iter().sum::<f32>();
            let stretches = 0..picture.width.saturating_sub(STRETCH);
            let Some(from) = stretches.max_by(|&a, &b| left_over(a).total_cmp(&left_over(b))) else { break };
            let near = from as f32 - 2.0..(from + STRETCH) as f32 + 2.0;

            let mut found: Option<(Reading, Vec<Option<usize>>)> = None;
            let mut pen = best.position.start;
            for (number, &old) in glyphs.iter().enumerate() {
                let (start, width) = (pen, self.advance(old));
                pen += width;
                if pen <= near.start || start >= near.end {
                    continue;
                }
                let all = std::iter::once(None).chain((0..self.font.chars.len()).map(Some));
                for new in all.filter(|&new| new != old && (self.advance(new) - width).abs() <= WIDTH) {
                    let mut changed = glyphs.clone();
                    changed[number] = new;
                    let reading = self.judge_with(cut, picture, &changed, best.position);
                    if found.as_ref().is_none_or(|(other, _)| reading.worst < other.worst) {
                        found = Some((reading, changed));
                    }
                }
            }
            // One bad spot less counts for more than a slightly larger error in the whole line,
            // which its exact place makes up for.
            let better = found.filter(|(new, _)| new.worst < best.worst && new.error < best.error * 1.25);
            let Some((mut better, mut glyphs)) = better else { break };
            // Without a mark that was none, the line can start or end with spaces.
            while glyphs.first() == Some(&None) {
                glyphs.remove(0);
                better.position.start += self.font.space;
            }
            while glyphs.last() == Some(&None) {
                glyphs.pop();
            }
            better = self.judge_with(cut, picture, &glyphs, better.position);
            let place = self.refine(cut, picture, &glyphs, better.position, picture.width);
            let refined = self.judge_with(cut, picture, &glyphs, place);
            best = if refined.error < better.error { refined } else { better };
        }
        best
    }

    /// The letters of a text, with None for a space. None if the font lacks one of them.
    pub(crate) fn glyphs(&self, text: &str) -> Option<Vec<Option<usize>>> {
        text.chars().map(|char| if char == ' ' { Some(None) } else { self.font.index(char).map(Some) }).collect()
    }

    pub(crate) fn text(&self, glyphs: &[Option<usize>]) -> String {
        glyphs.iter().map(|glyph| glyph.map_or(' ', |glyph| self.font.chars[glyph])).collect()
    }

    fn advance(&self, glyph: Option<usize>) -> f32 {
        glyph.map_or(self.font.space, |glyph| self.font.advances[glyph])
    }

    /// Reads a line's first `width` columns.
    pub(crate) fn begin(&self, cut: &mut Cut, picture: &Picture, at: Position, width: usize, beam: usize) -> Try {
        self.draw(cut, at.top);
        let (glyphs, cost) = self.decode(cut, picture, at, width.min(picture.width), beam, BEHIND);
        Try { cost, at, glyphs }
    }

    fn judge_with(&self, cut: &mut Cut, picture: &Picture, glyphs: &[Option<usize>], position: Position) -> Reading {
        let (columns, gain) = self.compare(cut, picture, glyphs, position, picture.width);
        let text: Vec<f32> = picture
            .cover
            .as_chunks::<ROWS>()
            .0
            .iter()
            .map(|column| column.iter().filter(|&&value| value > 0.0).count() as f32)
            .collect();
        let rms = |from: usize, to: usize| {
            let pixels: f32 = text[from..to].iter().sum();
            (columns[from..to].iter().sum::<f32>() / pixels.max(12.0)).sqrt()
        };
        let worst = (0..picture.width.saturating_sub(STRETCH)).map(|x| rms(x, x + STRETCH)).fold(0.0, f32::max);
        Reading {
            text: self.text(glyphs),
            error: rms(0, picture.width),
            worst,
            limit: if self.font.size < SMALL { WORST_IN_SMALL } else { WORST },
            position: Position { gain, ..position },
        }
    }
}
