//! The shapes and widths of the letters.

use std::ops::RangeInclusive;

/// Nodes of a glyph's grid per pixel.
pub const FINE: usize = 4;
/// The box around a glyph, in pixels, with room for the largest text. The pen is `LEFT` pixels from its
/// left side.
pub const BOX_W: usize = 28;
pub const BOX_H: usize = 28;
pub const LEFT: usize = 3;
pub const NODES_X: usize = BOX_W * FINE;
pub const NODES_Y: usize = BOX_H * FINE;
/// Nodes of one glyph, row by row.
pub const NODES: usize = NODES_X * NODES_Y;

/// How much of a pixel text covers, from its brightness in the text's color.
///
/// The game blends text in linear light, so brightness does not go up evenly with it.
pub fn linear(value: f32) -> f32 {
    if value <= 0.04045 { value / 12.92 } else { ((value + 0.055) / 1.055).powf(2.4) }
}

/// The part of a letter's box that the game draws, in pixels from the box's corner.
#[derive(Clone, Copy, Debug)]
pub struct Frame {
    pub left: f32,
    pub top: f32,
    pub right: f32,
    pub bottom: f32,
}

impl Frame {
    /// Around everything.
    const WIDE: Frame = Frame { left: f32::MIN, top: f32::MIN, right: f32::MAX, bottom: f32::MAX };

    pub fn has_column(&self, x: f32) -> bool {
        self.left <= x && x <= self.right
    }

    pub fn has_row(&self, y: f32) -> bool {
        self.top <= y && y <= self.bottom
    }
}

/// The letters of the chat, at one size.
#[derive(Clone, Debug, Default)]
pub struct Font {
    /// As a share of the size that was learned.
    pub size: f32,
    /// Without the space.
    pub chars: Vec<char>,
    /// How far each letter moves the pen, in pixels.
    pub advances: Vec<f32>,
    pub space: f32,
    /// `NODES` values for each letter.
    pub shapes: Vec<f32>,
    /// What the game draws of each letter. Empty if that is not taken into account.
    pub frames: Vec<Frame>,
}

/// Where a glyph is drawn: the first pixel of its box, and the grid's nodes for that pixel.
#[derive(Clone, Copy, Debug)]
pub struct Place {
    pub x: i32,
    pub y: i32,
    pub node_x: i32,
    pub node_y: i32,
    /// The weights of the two nodes around each pixel, across and down.
    pub across: [f32; 2],
    pub down: [f32; 2],
}

impl Place {
    /// For a pen at `pen` pixels from the left, and the top of the box at `top`.
    pub fn new(pen: f32, top: f32) -> Place {
        let axis = |start: f32| {
            let pixel = start.ceil();
            let node = (pixel - start) * FINE as f32;
            let first = node.floor();
            (pixel as i32, first as i32, [1.0 - (node - first), node - first])
        };
        let (x, node_x, across) = axis(pen - LEFT as f32);
        let (y, node_y, down) = axis(top);
        Place { x, y, node_x, node_y, across, down }
    }
}

/// Before the numbers in a font file.
const MARK: &[u8] = b"chatfont 1\n";
/// One step of a shape's values in the file.
const STEP: f32 = 1.0 / 64.0;
/// Nodes across and down in the file, which has no room for larger text.
const FILE_X: usize = 20 * FINE;
const FILE_NODES: usize = FILE_X * FILE_X;

/// At these sizes the learned shapes fit as they are, only drawn larger or smaller. They are close to
/// the sizes that the font was learned from, and most rare letters fit better this way. Those that do not
/// are the reason for [`Font::drawn_anew`].
const LEARNED: RangeInclusive<f32> = 0.8..=1.0;
/// How many pixels the edge of a letter is wide, from black to full. The game draws it like that at every size.
const EDGE: f32 = 0.9;
/// Below this, a learned shape is no edge any more, but noise.
const FAINT: f32 = 0.08;
/// An edge that is drawn smaller needs more of its faint side than was learned: so many nodes.
const REACH: i32 = 5;
/// The game draws a letter inside a rectangle, this many pixels away from its outline at size 1, and
/// nothing outside it. Mostly that is one row of faint pixels under or over a letter.
const PADDING: f32 = 0.35;

/// Where a shape crosses `level`, in nodes.
fn outline(shape: &[f32; NODES], level: f32, mut with: impl FnMut(f32, f32)) {
    let value = |x: usize, y: usize| shape[y * NODES_X + x] - level;
    for y in 0..NODES_Y {
        for x in 0..NODES_X {
            let here = value(x, y);
            if x + 1 < NODES_X && (here > 0.0) != (value(x + 1, y) > 0.0) {
                with(x as f32 + here / (here - value(x + 1, y)), y as f32);
            }
            if y + 1 < NODES_Y && (here > 0.0) != (value(x, y + 1) > 0.0) {
                with(x as f32, y as f32 + here / (here - value(x, y + 1)));
            }
        }
    }
}

/// How many pixels each node is inside the outline of a letter, or, below zero, outside it. No node
/// is further outside than `FAR_OUT`.
fn depths(shape: &[f32; NODES]) -> Vec<f32> {
    let depth = |value: f32| (value - 0.5) * EDGE;
    let mut depths: Vec<f32> = shape.iter().map(|&value| if value > FAINT { depth(value) } else { FAR_OUT }).collect();
    outline(shape, FAINT, |x, y| {
        let near = |at: f32, end: usize| (at as i32 - REACH).max(0)..=(at as i32 + REACH).min(end as i32 - 1);
        for node_y in near(y, NODES_Y) {
            for node_x in near(x, NODES_X) {
                let node = node_y as usize * NODES_X + node_x as usize;
                if shape[node] <= FAINT {
                    let away = (x - node_x as f32).hypot(y - node_y as f32) / FINE as f32;
                    depths[node] = depths[node].max(depth(FAINT) - away);
                }
            }
        }
    });
    depths
}
const FAR_OUT: f32 = (FAINT - 0.5) * EDGE - REACH as f32 / FINE as f32;

/// What the game draws of a letter, at size 1.
fn frame(shape: &[f32; NODES]) -> Frame {
    let mut frame = Frame { left: f32::MAX, top: f32::MAX, right: f32::MIN, bottom: f32::MIN };
    outline(shape, 0.5, |x, y| {
        let (x, y) = (x / FINE as f32, y / FINE as f32);
        frame.left = frame.left.min(x - PADDING);
        frame.top = frame.top.min(y - PADDING);
        frame.right = frame.right.max(x + PADDING);
        frame.bottom = frame.bottom.max(y + PADDING);
    });
    if frame.left < frame.right { frame } else { Frame::WIDE }
}

/// Draws a grid like that of a glyph `by` as large, around the pen. It has the value `outside` around it.
fn resize(grid: &[f32; NODES], by: f32, outside: f32, to: &mut [f32; NODES], value: impl Fn(f32) -> f32) {
    let pen = (LEFT * FINE) as f32;
    // For each node its neighbours in the grid, and how far it is from the first to the second.
    let axis = |pen: f32| -> [(i32, f32); NODES_X] {
        std::array::from_fn(|node| {
            let at = (node as f32 - pen) / by + pen;
            (at.floor() as i32, at - at.floor())
        })
    };
    let (across, down) = (axis(pen), axis(0.0));
    let node = |x: i32, y: i32| -> f32 {
        let inside = (0..NODES_X as i32).contains(&x) && (0..NODES_Y as i32).contains(&y);
        if inside { grid[y as usize * NODES_X + x as usize] } else { outside }
    };
    for (row, (y, lower)) in to.as_chunks_mut::<NODES_X>().0.iter_mut().zip(down) {
        for (to, (x, right)) in row.iter_mut().zip(across) {
            let upper = node(x, y) * (1.0 - right) + node(x + 1, y) * right;
            let under = node(x, y + 1) * (1.0 - right) + node(x + 1, y + 1) * right;
            *to = value(upper * (1.0 - lower) + under * lower);
        }
    }
}
const _: () = assert!(NODES_X == NODES_Y);

impl Font {
    /// The game's chat font, at the largest of the sizes seen so far.
    pub fn game() -> Font {
        Font::from_bytes(include_bytes!("../game.font")).expect("the font file is valid")
    }

    pub fn from_bytes(bytes: &[u8]) -> Option<Font> {
        let (space, letters) = bytes.strip_prefix(MARK)?.split_first_chunk::<4>()?;
        let (letters, rest) = letters.as_chunks::<{ 8 + FILE_NODES }>();
        if !rest.is_empty() {
            return None;
        }
        let mut font = Font { size: 1.0, space: f32::from_le_bytes(*space), ..Font::default() };
        for letter in letters {
            let number = |at: usize| [letter[at], letter[at + 1], letter[at + 2], letter[at + 3]];
            font.chars.push(char::from_u32(u32::from_le_bytes(number(0)))?);
            font.advances.push(f32::from_le_bytes(number(4)));
            for row in letter[8..].as_chunks::<FILE_X>().0 {
                font.shapes.extend(row.iter().map(|&value| f32::from(value as i8) * STEP));
                font.shapes.extend([0.0; NODES_X - FILE_X]);
            }
            font.shapes.resize(font.chars.len() * NODES, 0.0);
        }
        Some(font)
    }

    /// The font with the letters of this text alone.
    pub fn only(&self, text: &str) -> Font {
        let wanted: Vec<usize> = (0..self.chars.len()).filter(|&glyph| text.contains(self.chars[glyph])).collect();
        Font {
            size: self.size,
            chars: wanted.iter().map(|&glyph| self.chars[glyph]).collect(),
            advances: wanted.iter().map(|&glyph| self.advances[glyph]).collect(),
            space: self.space,
            shapes: wanted.iter().flat_map(|&glyph| self.shape(glyph)).copied().collect(),
            frames: wanted.iter().filter_map(|&glyph| self.frames.get(glyph)).copied().collect(),
        }
    }

    /// The learned font at another size.
    pub fn scaled(&self, by: f32) -> Font {
        Outlines::new(self).scaled(by)
    }

    /// The same, but with the edges as wide as the game draws them, where `scaled` keeps those of the learned
    /// shapes. Some letters fit better this way, such as an x after another, and some worse. None at
    /// the sizes where there is only one way.
    pub fn drawn_anew(&self, by: f32) -> Option<Font> {
        LEARNED.contains(&by).then(|| Outlines::new(self).drawn_anew(by))
    }

    pub fn index(&self, char: char) -> Option<usize> {
        self.chars.iter().position(|known| *known == char)
    }

    pub fn shape(&self, glyph: usize) -> &[f32] {
        &self.shapes[glyph * NODES..(glyph + 1) * NODES]
    }

    /// What the game draws of a letter.
    pub fn frame(&self, glyph: usize) -> Frame {
        self.frames.get(glyph).copied().unwrap_or(Frame::WIDE)
    }
}

/// The grids of each letter in both.
fn letters<'g>(to: &'g mut [f32], from: &'g [f32]) -> impl Iterator<Item = (&'g mut [f32; NODES], &'g [f32; NODES])> {
    to.as_chunks_mut().0.iter_mut().zip(from.as_chunks().0)
}

/// The learned font, prepared to be drawn at many sizes.
///
/// The game does not draw wider edges on larger letters, so they have to be drawn anew: from how far
/// each point is inside of the outline.
pub struct Outlines {
    font: Font,
    /// `NODES` values for each letter, see [`depths`].
    depths: Vec<f32>,
    frames: Vec<Frame>,
}

impl Outlines {
    pub fn new(font: &Font) -> Outlines {
        let shapes = || font.shapes.as_chunks::<NODES>().0.iter();
        Outlines {
            font: font.clone(),
            depths: shapes().flat_map(depths).collect(),
            frames: shapes().map(frame).collect(),
        }
    }

    /// The letters of this text alone, which are far quicker to draw.
    pub fn only(&self, text: &str) -> Outlines {
        let wanted = |glyph: &usize| text.contains(self.font.chars[*glyph]);
        let wanted = || (0..self.font.chars.len()).filter(wanted);
        Outlines {
            font: self.font.only(text),
            depths: wanted().flat_map(|glyph| &self.depths[glyph * NODES..][..NODES]).copied().collect(),
            frames: wanted().map(|glyph| self.frames[glyph]).collect(),
        }
    }

    pub fn scaled(&self, by: f32) -> Font {
        if !LEARNED.contains(&by) {
            return self.drawn_anew(by);
        }
        let mut font = self.spaced(by);
        for (to, shape) in letters(&mut font.shapes, &self.font.shapes) {
            resize(shape, by, 0.0, to, |value| value);
        }
        font
    }

    /// The font with the widths of its letters at another size, but not yet their shapes.
    fn spaced(&self, by: f32) -> Font {
        let mut font = Font { size: self.font.size * by, space: self.font.space * by, ..self.font.clone() };
        font.advances.iter_mut().for_each(|width| *width *= by);
        font
    }

    fn drawn_anew(&self, by: f32) -> Font {
        let mut font = self.spaced(by);
        for (to, depths) in letters(&mut font.shapes, &self.depths) {
            resize(depths, by, FAR_OUT, to, |depth| (0.5 + depth * by / EDGE).clamp(0.0, 1.0));
        }
        let pen = LEFT as f32;
        font.frames = self.frames.clone();
        for frame in &mut font.frames {
            let Frame { left, top, right, bottom } = *frame;
            let across = |x: f32| (x - pen) * by + pen;
            *frame = Frame { left: across(left), top: top * by, right: across(right), bottom: bottom * by };
        }
        font
    }
}
