"""What opens first: go on into the app, or install the new version."""
from __future__ import annotations
import tkinter as tk

from . import ornaments, theme as t
from .definitions import APP_NAME, APP_VERSION
from .widgets import button, label, set_text, title


class StartScreen(tk.Frame):
    """Covers the main window until the user goes on. Going on never waits for the internet."""
    def __init__(self, parent, app, on_leave, on_guide):
        super().__init__(parent, bg=t.BG)
        self.app, self.found = app, None
        middle = tk.Frame(self, bg=t.BG)
        middle.place(relx=0.5, rely=0.47, anchor='center')
        self.emblem = ornaments.emblem(middle, 190, t.BG)
        tk.Label(middle, image=self.emblem, bg=t.BG, bd=0).pack()
        title(middle, APP_NAME, 40).pack(pady=(t.px(6), 0))
        ornaments.rule(middle, t.px(420)).pack(pady=(t.px(10), t.px(8)))
        label(middle, f'Version {APP_VERSION}', 13, color=t.MUTED).pack()
        self.box = tk.Frame(middle, bg=t.PANEL, padx=t.px(26), pady=t.px(16))
        ornaments.Frame(self.box, outside=t.BG)
        self.news = label(self.box, '', 18, True, color=t.ACCENT)
        self.news.pack()
        self.note = label(self.box, 'The app closes, updates and opens again. Your sessions and settings stay.', 13, color=t.SOFT)
        self.note.pack(pady=(t.px(6), 0))
        self.state = label(middle, '', 14, color=t.SOFT)
        self.guide = button(middle, 'Guide', on_guide)
        if app.region:  # without it, going on already opens the guide
            self.guide.pack(side='bottom', pady=(t.px(12), 0))
        self.buttons = tk.Frame(middle, bg=t.BG)
        self.buttons.pack(side='bottom', pady=(t.px(20), 0))
        self.go_text = 'Continue' if app.region else 'Get started'
        self.go_on, self.on_leave = None, on_leave
        self.show(app.updater)

    def show(self, updater):
        found = updater.release is not None
        if self.go_on is None or found != self.found:
            self.found = found
            for child in self.buttons.winfo_children():
                child.destroy()
            self.update_button = button(self.buttons, '', lambda: updater.press(ask=False), primary=found)
            self.go_on = button(self.buttons, self.go_text, self.on_leave, primary=not found)
            for b in (self.update_button, self.go_on) if found else (self.go_on, self.update_button):
                b.configure(width=18)
                b.pack(side='left', padx=t.px(6))
            if found:
                set_text(self.news, f'Version {updater.release.version} is available')
                self.box.pack(pady=(t.px(18), 0))
            else:
                self.box.pack_forget()
        ready = updater.usable and not updater.busy
        set_text(self.update_button, 'Update' if found else 'Check for updates', state='normal' if ready else 'disabled',
                 bg=t.ACCENT if found and ready else t.BUTTON)
        self.update_button.outline(t.ACCENT if found and ready else t.BUTTON_LINE)
        said = '' if found and updater.text == updater.available else updater.text
        said = '\n'.join(x for x in (updater.outcome, said) if x)
        set_text(self.state, said)
        self.state.pack(side='bottom', pady=(t.px(18), 0)) if said else self.state.pack_forget()
