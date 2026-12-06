"""Native name entry and management for remembered faces."""

import logging
import sqlite3
import tkinter as tk
from tkinter import messagebox, ttk

import cv2
from PIL import Image, ImageTk

from src.face_memory import FaceEnrollment
from src.face_profiles import FaceProfiles

logger = logging.getLogger(__name__)


def _dialog(title: str) -> tk.Tk:
    window = tk.Tk()
    window.title(title)
    window.resizable(False, False)
    window.bind("<Escape>", lambda _event: window.destroy())
    window.attributes("-topmost", True)
    window.after_idle(lambda: window.attributes("-topmost", False))
    return window


def name_face(profiles: FaceProfiles, enrollment: FaceEnrollment) -> bool:
    window = _dialog("Remember a face")
    content = ttk.Frame(window, padding=18)
    content.grid(sticky="nsew")

    portrait = Image.fromarray(cv2.cvtColor(enrollment.portrait, cv2.COLOR_BGR2RGB))
    photo = ImageTk.PhotoImage(portrait, master=window)
    ttk.Label(content, image=photo).grid(row=0, column=0, rowspan=4, padx=(0, 16), sticky="n")
    ttk.Label(content, text="What is this person's name?").grid(row=0, column=1, sticky="w")
    entry = ttk.Entry(content, width=32)
    entry.grid(row=1, column=1, sticky="ew", pady=(5, 8))
    ttk.Label(
        content,
        text="Ask before saving someone else's face. Their name and face template stay on this device.",
        wraplength=260,
    ).grid(row=2, column=1, sticky="w")
    error_text = tk.StringVar(master=window)
    ttk.Label(content, textvariable=error_text, foreground="#a12626", wraplength=260).grid(
        row=3, column=1, sticky="w", pady=(4, 0),
    )

    saved = False

    def save(_event=None) -> None:
        nonlocal saved
        try:
            profiles.add(entry.get(), enrollment.embeddings)
        except ValueError as error:
            error_text.set(str(error))
        except (OSError, sqlite3.Error) as error:
            logger.warning("Could not save a face profile: %s", error)
            error_text.set("Could not save the face. Please try again.")
        else:
            saved = True
            window.destroy()

    buttons = ttk.Frame(content)
    buttons.grid(row=4, column=0, columnspan=2, sticky="e", pady=(12, 0))
    ttk.Button(buttons, text="Not now", command=window.destroy).pack(side="left", padx=(0, 8))
    ttk.Button(buttons, text="Save face", command=save).pack(side="left")
    window.bind("<Return>", save)
    window.after_idle(entry.focus_force)
    window.mainloop()
    return saved


def manage_faces(profiles: FaceProfiles) -> None:
    window = _dialog("Remembered faces")
    content = ttk.Frame(window, padding=18)
    content.pack(fill="both", expand=True)
    count = tk.StringVar(master=window)
    ttk.Label(content, textvariable=count).grid(row=0, column=0, columnspan=2, sticky="w")
    names = tk.Listbox(content, width=42, height=8, exportselection=False)
    names.grid(row=1, column=0, pady=8, sticky="nsew")
    scroll = ttk.Scrollbar(content, orient="vertical", command=names.yview)
    scroll.grid(row=1, column=1, pady=8, sticky="ns")
    names.configure(yscrollcommand=scroll.set)
    people = []

    def refresh() -> None:
        names.delete(0, tk.END)
        try:
            people[:] = profiles.list()
        except (OSError, ValueError, TypeError, sqlite3.Error) as error:
            logger.warning("Could not list face profiles: %s", error)
            people.clear()
            count.set("Could not open remembered faces.")
        else:
            count.set(f"Saved on this device: {len(people)}" if people else "No faces saved yet.")
            for person in people:
                names.insert(tk.END, person.name)
        forget.state(["disabled"])

    def remove() -> None:
        selected = names.curselection()
        if not selected:
            return
        person = people[selected[0]]
        if not messagebox.askyesno("Forget face?", f"Remove the saved face for {person.name}?", parent=window):
            return
        try:
            profiles.remove(person.id)
        except (OSError, sqlite3.Error) as error:
            logger.warning("Could not remove a face profile: %s", error)
            messagebox.showerror("Couldn't forget face", "Please try again.", parent=window)
        refresh()

    buttons = ttk.Frame(content)
    buttons.grid(row=2, column=0, columnspan=2, sticky="e")
    forget = ttk.Button(buttons, text="Forget selected face", command=remove)
    forget.pack(side="left", padx=(0, 8))
    ttk.Button(buttons, text="Done", command=window.destroy).pack(side="left")
    names.bind("<<ListboxSelect>>", lambda _event: forget.state(
        ["!disabled"] if names.curselection() else ["disabled"],
    ))
    refresh()
    window.mainloop()
