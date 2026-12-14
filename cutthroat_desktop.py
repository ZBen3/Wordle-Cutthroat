"""Desktop interface for the offline Wordle: Cutthroat game."""

import os
import queue
import random
import subprocess
import sys
import threading
import tkinter as tk
from string import ascii_lowercase

from cutthroat_release import APP_NAME, REPOSITORY
from cutthroat_updates import download_update
from wordle import ABSENT, ATTEMPTS, EXACT, PRESENT, can_submit, clues_for, load_dictionary

BG = "#11131d"
PANEL = "#1b2030"
EDGE = "#3c4561"
TEXT = "#f4f5ff"
MUTED = "#aeb8d3"
ACCENT = "#b7a5ff"
COLORS = {EXACT: "#215c46", PRESENT: "#76511b", ABSENT: "#34394d"}
PRIORITY = {ABSENT: 0, PRESENT: 1, EXACT: 2}


class Cutthroat:
    def __init__(self, root):
        self.root = root
        root.title(APP_NAME)
        root.configure(bg=BG)
        root.resizable(False, False)
        self.words = load_dictionary()
        self.answers = {
            length: sorted(word for word in self.words if len(word) == length)
            for length in ATTEMPTS
        }

        header = tk.Frame(root, bg=PANEL, padx=22, pady=12)
        header.pack(fill="x")
        tk.Label(header, text=APP_NAME, bg=PANEL, fg=TEXT,
                 font=("Helvetica", 23, "bold")).pack(side="left")
        self.button(header, "New round", self.new_round).pack(side="right")

        controls = tk.Frame(root, bg=BG)
        controls.pack(pady=(11, 5))
        self.modes = {}
        for length in ATTEMPTS:
            button = self.button(controls, f"{length} letters",
                                 lambda size=length: self.new_round(size))
            button.pack(side="left", padx=4)
            self.modes[length] = button

        self.status = tk.Label(root, bg=BG, fg=MUTED, font=("Helvetica", 13))
        self.status.pack(pady=(0, 4))
        self.board = tk.Canvas(root, width=510, height=294, bg=BG, highlightthickness=0)
        self.board.pack()
        legend = tk.Frame(root, bg=BG)
        legend.pack(pady=(4, 8))
        for clue, label in ((EXACT, "Right spot"), (PRESENT, "Elsewhere"), (ABSENT, "No match")):
            tk.Label(legend, text=label, bg=COLORS[clue], fg=TEXT,
                     padx=8, pady=3).pack(side="left", padx=4)

        self.keys = {}
        for keys in ("qwertyuiop", "asdfghjkl", "zxcvbnm"):
            row = tk.Frame(root, bg=BG)
            row.pack(pady=2)
            if keys.startswith("z"):
                self.button(row, "Enter", self.submit).pack(side="left", padx=2)
            for key in keys:
                button = self.button(row, key.upper(), lambda char=key: self.type_letter(char), 2)
                button.pack(side="left", padx=2)
                self.keys[key] = button
            if keys.startswith("z"):
                self.button(row, "Delete", self.backspace).pack(side="left", padx=2)
        tk.Frame(root, height=12, bg=BG).pack()
        root.bind("<KeyPress>", self.keypress)
        self.new_round(5)
        if REPOSITORY:
            self.updates = queue.Queue()
            threading.Thread(target=self.check_update, daemon=True).start()
            root.after(400, self.show_update)

    def check_update(self):
        try:
            self.updates.put(download_update())
        except (OSError, ValueError, KeyError, TypeError):
            self.updates.put(None)

    def show_update(self):
        try:
            path = self.updates.get_nowait()
        except queue.Empty:
            self.root.after(400, self.show_update)
            return
        if path is not None:
            self.button(self.root, "Update downloaded   ·   Open folder",
                        lambda: self.open_update_folder(path.parent)).pack(pady=(0, 8))

    def open_update_folder(self, folder):
        if sys.platform == "win32":
            os.startfile(folder)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(folder)])

    def button(self, parent, label, callback, width=None):
        # A label gives the same key colors on Aqua and Windows.
        widget = tk.Label(parent, text=label, bg=PANEL, fg=TEXT, padx=7, pady=6,
                          font=("Helvetica", 12, "bold"), cursor="hand2", takefocus=True)
        if width is not None:
            widget.configure(width=width)
        widget.bind("<Button-1>", lambda event: callback())
        widget.bind("<space>", lambda event: (callback(), "break")[1])
        return widget

    def new_round(self, length=None):
        self.length = self.length if length is None else length
        self.answer = random.choice(self.answers[self.length])
        self.guesses = []
        self.draft = ""
        self.finished = False
        self.key_clues = {}
        for size, button in self.modes.items():
            active = size == self.length
            button.configure(bg=ACCENT if active else PANEL, fg=BG if active else TEXT)
        self.status.configure(text=f"{ATTEMPTS[self.length]} guesses left")
        self.refresh()

    def refresh(self):
        self.board.delete("all")
        attempts = ATTEMPTS[self.length]
        step = min(43, 288 // attempts)
        left = (510 - self.length * step) // 2
        top = (294 - attempts * step) // 2
        for row in range(attempts):
            letters, clues = self.guesses[row] if row < len(self.guesses) else ("", ())
            active = row == len(self.guesses) and not self.finished
            if active:
                letters = self.draft
            for col in range(self.length):
                x, y = left + col * step, top + row * step
                clue = clues[col] if clues else None
                fill = COLORS.get(clue, PANEL)
                edge = ACCENT if active and col == len(letters) else EDGE
                self.board.create_rectangle(x, y, x + step - 5, y + step - 5,
                                            fill=fill, outline=edge, width=2)
                if col < len(letters):
                    self.board.create_text(x + (step - 5) / 2, y + (step - 5) / 2,
                                           text=letters[col].upper(), fill=TEXT,
                                           font=("Helvetica", 17, "bold"))
        for key, button in self.keys.items():
            button.configure(bg=COLORS.get(self.key_clues.get(key), PANEL))

    def keypress(self, event):
        if event.keysym in ("Return", "KP_Enter"):
            self.submit()
        elif event.keysym in ("BackSpace", "Delete"):
            self.backspace()
        elif event.char and event.char.lower() in ascii_lowercase:
            self.type_letter(event.char.lower())
        else:
            return
        return "break"

    def type_letter(self, letter):
        if not self.finished and len(self.draft) < self.length:
            self.draft += letter
            self.refresh()

    def backspace(self):
        if not self.finished:
            self.draft = self.draft[:-1]
            self.refresh()

    def submit(self):
        if self.finished or not can_submit(self.draft, self.length, self.words):
            return
        guess = self.draft
        clues = clues_for(guess, self.answer)
        self.guesses.append((guess, clues))
        self.draft = ""
        for letter, clue in zip(guess, clues):
            old = self.key_clues.get(letter)
            if old is None or PRIORITY[clue] > PRIORITY[old]:
                self.key_clues[letter] = clue
        remaining = ATTEMPTS[self.length] - len(self.guesses)
        self.finished = guess == self.answer or remaining == 0
        if guess == self.answer:
            message = f"Solved in {len(self.guesses)} " + ("guess" if len(self.guesses) == 1 else "guesses")
        elif self.finished:
            message = f"The word was {self.answer.upper()}"
        else:
            message = f"{remaining} {'guess' if remaining == 1 else 'guesses'} left"
        self.status.configure(text=message)
        self.refresh()


def main():
    root = tk.Tk()
    Cutthroat(root)
    root.mainloop()


if __name__ == "__main__":
    main()
