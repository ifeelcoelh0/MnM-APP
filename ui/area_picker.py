"""The user drags a box on the screen around what the app should read."""
from __future__ import annotations
import tkinter as tk

from . import theme as t

LEAST_WIDTH = 80


def pick_area(root: tk.Tk, text: str, least_height: int, done):
    """Calls done(box) once: {'left', 'top', 'width', 'height'}, {} when it is too small, None after Esc."""
    win = tk.Toplevel(root)
    win.attributes('-fullscreen', True)
    win.attributes('-topmost', True)
    win.attributes('-alpha', 0.30)
    win.configure(bg='black')
    canvas = tk.Canvas(win, bg='black', highlightthickness=0, cursor='cross')
    canvas.pack(fill='both', expand=True)
    canvas.create_text(win.winfo_screenwidth() // 2, 80, fill='white', font=t.font(28), text=text)
    start, box = [0, 0], [None]

    def press(ev):
        start[:] = [ev.x, ev.y]
        box[0] = canvas.create_rectangle(ev.x, ev.y, ev.x, ev.y, outline=t.ACCENT, width=3)

    def move(ev):
        if box[0]:
            canvas.coords(box[0], *start, ev.x, ev.y)

    def release(ev):
        found = {'left': min(start[0], ev.x) + win.winfo_rootx(), 'top': min(start[1], ev.y) + win.winfo_rooty(),
                 'width': abs(start[0] - ev.x), 'height': abs(start[1] - ev.y)}
        finish(found if found['width'] >= LEAST_WIDTH and found['height'] >= least_height else {})

    def finish(found):
        win.destroy()
        root.update_idletasks()
        done(found)
    canvas.bind('<ButtonPress-1>', press)
    canvas.bind('<B1-Motion>', move)
    canvas.bind('<ButtonRelease-1>', release)
    win.bind('<Escape>', lambda _: finish(None))
    win.focus_force()
