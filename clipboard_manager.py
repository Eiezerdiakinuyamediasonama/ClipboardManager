"""
Gestionnaire de presse-papiers (Windows) - historique illimite : textes, images, fichiers, videos, dossiers.

Lancement : double-clic sur Lancer.bat  (ou : python clipboard_manager.py)
Ouvrir la fenetre : Win+J  (ou Ctrl+Alt+V)
Capture d'ecran   : Win+Y  (ou Ctrl+Alt+S)
Fichiers : seul leur emplacement est garde ; un fichier deplace ou supprime ne peut plus etre colle.

  - Clic sur un element        -> il est colle tout de suite dans la fenetre d'avant.
  - "Selection multiple" coche -> on clique plusieurs elements (textes et/ou images),
                                  les numeros donnent l'ordre, puis
                                  "Coller tout ensemble" (ou Entree : rien n'est envoye) ou
                                  "Envoyer un par un" (chaque element devient un message, dernier compris).
  - Croix sur un element       -> le supprime.   "Tout selectionner" + "Supprimer" -> vide l'historique.
  - Echap ou clic ailleurs     -> ferme la fenetre.
"""
import ctypes
import hashlib
import html
import time
import winreg
import re
import io
import json
import os
import queue
import threading
import tkinter as tk
from ctypes import wintypes
from tkinter import ttk

from PIL import Image, ImageGrab, ImageTk

MAX_ITEMS = None  # None = historique illimite (mettre un nombre, ex. 200, pour limiter)
POLL_MS = 400
STEP_MS = 400  # delai entre deux collages successifs
HOTKEY_LABEL = "Win+J"
BASE_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "clipboard_manager")
IMG_DIR = os.path.join(BASE_DIR, "images")
DATA_FILE = os.path.join(BASE_DIR, "history.json")
SETTINGS_FILE = os.path.join(BASE_DIR, "settings.json")
os.makedirs(IMG_DIR, exist_ok=True)


def screenshots_dir():
    """Dossier des captures de Windows : Images/Screenshots (suit la redirection OneDrive)."""
    try:
        key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            pics = os.path.expandvars(winreg.QueryValueEx(k, "My Pictures")[0])
    except OSError:
        pics = os.path.join(os.path.expanduser("~"), "Pictures")
    d = os.path.join(pics, "Screenshots")
    os.makedirs(d, exist_ok=True)
    return d


def next_screenshot_path():
    d = screenshots_dir()
    nums = [int(m.group(1)) for f in os.listdir(d) if (m := re.fullmatch(r"Screenshot \((\d+)\)\.png", f))]
    return os.path.join(d, f"Screenshot ({max(nums, default=0) + 1}).png")

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
user32.GetClipboardData.restype = ctypes.c_void_p
user32.GetClipboardData.argtypes = [wintypes.UINT]
user32.EnumClipboardFormats.argtypes = [wintypes.UINT]
user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
kernel32.GlobalSize.argtypes = [ctypes.c_void_p]
kernel32.GlobalSize.restype = ctypes.c_size_t
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.OpenClipboard.argtypes = [wintypes.HWND]
user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
user32.SetClipboardData.restype = ctypes.c_void_p
kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = ctypes.c_void_p
kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]

MOD_ALT, MOD_CONTROL, MOD_WIN, MOD_NOREPEAT = 0x0001, 0x0002, 0x0008, 0x4000
VK_J = 0x4A
VK_SNAPSHOT = 0x2C
WM_HOTKEY = 0x0312
VK_CONTROL, VK_V, KEYEVENTF_KEYUP, VK_RETURN = 0x11, 0x56, 0x0002, 0x0D
CF_UNICODETEXT, CF_DIB, GMEM_MOVEABLE = 13, 8, 0x0002

ORDERS = {
    "Ordre de mes clics (1, 2, 3...)": "clicks",
    "De haut en bas (liste)": "top",
    "De bas en haut (liste)": "bottom",
}

# vitesse : (avant Entree apres un texte, avant Entree apres une image, apres Entree, entre deux collages, depart) en ms
SPEEDS = {
    "Rapide": (200, 600, 150, 200, 150),
    "Normal": (250, 900, 200, 300, 200),
    "Prudent (lent)": (600, 1200, 400, 400, 250),
}

SEPARATORS = {
    "Retour a la ligne": "\n",
    "Espace": " ",
    "Aucun": "",
    "Double retour a la ligne": "\n\n",
}


def _open_clipboard():
    for _ in range(20):
        if user32.OpenClipboard(None):
            return True
        threading.Event().wait(0.05)
    return False


def _raw(fmt):
    h = user32.GetClipboardData(fmt)
    if not h:
        return None
    size = kernel32.GlobalSize(h)
    p = kernel32.GlobalLock(h)
    if not p:
        return None
    try:
        return ctypes.string_at(p, size)
    finally:
        kernel32.GlobalUnlock(h)


def html_to_text(frag):
    nl = chr(10)
    frag = re.sub(r"(?is)<(script|style).*?</(script|style)>", "", frag)
    frag = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h[1-6]|pre|blockquote|ul|ol)>", nl, frag)
    frag = re.sub(r"<[^>]+>", "", frag)
    return re.sub(nl + "{3,}", nl + nl, html.unescape(frag)).strip()


def read_text_win32():
    """Lit le texte du presse-papiers : texte brut, sinon HTML converti, sinon texte ANSI.
    Renvoie (texte ou None, liste des formats presents)."""
    if not _open_clipboard():
        return None, ["clipboard-locked"]
    try:
        names, f = [], 0
        buf = ctypes.create_unicode_buffer(100)
        while True:
            f = user32.EnumClipboardFormats(f)
            if not f:
                break
            names.append(user32.GetClipboardFormatNameW(f, buf, 100) and buf.value or str(f))
        data = _raw(CF_UNICODETEXT)
        if data:
            t = data.decode("utf-16-le", "ignore").split("\x00")[0]
            if t.strip():
                return t, names
        data = _raw(user32.RegisterClipboardFormatW("HTML Format")) if "HTML Format" in names else None
        if data:
            raw = data.decode("utf-8", "ignore")
            a, b = raw.find("<!--StartFragment-->"), raw.find("<!--EndFragment-->")
            t = html_to_text(raw[a + 20:b] if 0 <= a < b else raw[raw.find("<"):])
            if t:
                return t, names
        data = _raw(1)  # CF_TEXT
        if data:
            t = data.split(b"\x00")[0].decode("mbcs", "ignore")
            if t.strip():
                return t, names
        return None, names
    finally:
        user32.CloseClipboard()


def read_image_raw(names):
    """Secours pour les images que Pillow ne lit pas : format 'PNG' enregistre, ou DIBV5."""
    if not _open_clipboard():
        return None
    try:
        for n in ("PNG", "image/png"):
            if n in names:
                data = _raw(user32.RegisterClipboardFormatW(n))
                if data:
                    try:
                        return Image.open(io.BytesIO(data)).copy()
                    except Exception:
                        pass
        for fmt in (17, 8):  # CF_DIBV5, CF_DIB
            data = _raw(fmt)
            if data and len(data) > 40:
                hdr = int.from_bytes(data[:4], "little")
                comp = int.from_bytes(data[16:20], "little")
                off = 14 + hdr + (12 if hdr == 40 and comp == 3 else 0)
                bmp = b"BM" + (14 + len(data)).to_bytes(4, "little") + bytes(4) + off.to_bytes(4, "little") + data
                try:
                    return Image.open(io.BytesIO(bmp)).copy()
                except Exception:
                    pass
        return None
    finally:
        user32.CloseClipboard()


def log_debug(msg):
    try:
        with open(os.path.join(BASE_DIR, "debug.log"), "a", encoding="utf-8") as f:
            f.write(msg + chr(10))
    except OSError:
        pass


def put_on_clipboard(fmt, payload: bytes):
    """Place des donnees brutes dans le presse-papiers Windows."""
    for _ in range(20):
        if user32.OpenClipboard(None):
            break
        threading.Event().wait(0.05)
    else:
        return False
    try:
        user32.EmptyClipboard()
        h = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(payload))
        p = kernel32.GlobalLock(h)
        ctypes.memmove(p, payload, len(payload))
        kernel32.GlobalUnlock(h)
        user32.SetClipboardData(fmt, h)
    finally:
        user32.CloseClipboard()
    return True


def set_text(text):
    return put_on_clipboard(CF_UNICODETEXT, text.encode("utf-16-le") + b"\x00\x00")


def set_image(img):
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "BMP")
    return put_on_clipboard(CF_DIB, buf.getvalue()[14:])  # sans l'en-tete de fichier BMP


def set_files(paths):
    """Met des fichiers dans le presse-papiers (CF_HDROP), comme un Ctrl+C dans l'Explorateur."""
    header = (20).to_bytes(4, "little") + bytes(12) + (1).to_bytes(4, "little")  # DROPFILES, chemins en UTF-16
    names = "".join(p + chr(0) for p in paths) + chr(0)
    return put_on_clipboard(15, header + names.encode("utf-16-le"))


def describe_files(paths):
    """Texte d'une carte : type, nom(s) et taille. Les fichiers restent a leur emplacement d'origine."""
    videos = (".mp4", ".mov", ".avi", ".mkv", ".webm", ".wmv", ".m4v")
    lines = []
    for p in paths[:3]:
        name = os.path.basename(p.rstrip("\\/")) or p
        try:
            if os.path.isdir(p):
                kind, size = "Dossier", ""
            else:
                kind = "Video" if p.lower().endswith(videos) else "Fichier"
                n = os.path.getsize(p)
                size = f"  ({n / 1048576:.1f} Mo)" if n >= 1048576 else f"  ({max(1, n // 1024)} Ko)"
        except OSError:
            kind, size = "Introuvable", ""
        if len(name) > 45:
            name = name[:30] + "..." + name[-12:]
        lines.append(f"[{kind}] {name}{size}")
    if len(paths) > 3:
        lines.append(f"+ {len(paths) - 3} autre(s)")
    return chr(10).join(lines)


class App:
    BG, CARD, HOVER, ACCENT, TXT, SUB = "#f3f3f3", "#ffffff", "#ebebeb", "#0067c0", "#1b1b1b", "#6b6b6b"
    W, H = 400, 630

    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Presse-papiers")
        self.root.configure(bg=self.BG)
        self.root.minsize(340, 400)
        self.history = self.load()      # liste de dicts, le plus recent en premier
        self.order = []                 # cles selectionnees (mode multiple), dans l'ordre des clics
        st = self.load_settings()
        self.multi = tk.BooleanVar(value=st.get("multi", True))  # selection multiple par defaut
        self.thumbs = {}
        self.busy = False
        self.retries = 0
        self.shown = 50
        self.last_seq = user32.GetClipboardSequenceNumber()
        self.prev_hwnd = None
        self.hotkey_q = queue.Queue()

        self.build_ui()
        self.refresh()
        self.root.protocol("WM_DELETE_WINDOW", self.hide)  # fermer = masquer
        self.root.bind("<Escape>", lambda e: self.hide())
        self.root.bind("<Return>", self.on_enter)
        self.root.bind("<KP_Enter>", self.on_enter)
        self.root.bind("<FocusOut>", self.on_focus_out)
        self.root.bind_all("<MouseWheel>", self.on_wheel)
        self.root.geometry(f"{self.W}x{self.H}")
        self.root.withdraw()  # demarre cache : Ctrl+Alt+V pour l'ouvrir
        threading.Thread(target=self.hotkey_thread, daemon=True).start()
        self.root.after(POLL_MS, self.poll)
        self.root.after(30, self.check_hotkeys)

    # ---------- interface ----------
    def build_ui(self):
        top = tk.Frame(self.root, bg=self.BG)
        top.pack(fill="x", padx=10, pady=(10, 4))
        tk.Label(top, text="Presse-papiers", bg=self.BG, fg=self.TXT, font=("Segoe UI", 12, "bold")).pack(side="left")
        self.btn_all = tk.Button(top, text="Tout selectionner", relief="flat", bg=self.BG, fg=self.ACCENT,
                                 activebackground=self.HOVER, cursor="hand2", command=self.toggle_select_all)
        self.btn_all.pack(side="right")
        tk.Checkbutton(top, text="Selection multiple", variable=self.multi, command=self.on_toggle_multi,
                       bg=self.BG, activebackground=self.BG, fg=self.TXT, font=("Segoe UI", 9),
                       cursor="hand2").pack(side="right", padx=8)

        self.hint = tk.Label(self.root, bg=self.BG, fg=self.SUB, font=("Segoe UI", 9), anchor="w", justify="left")
        self.hint.pack(fill="x", padx=12)

        # barre du bas (visible seulement en mode selection multiple) : packee d'abord pour rester en bas
        self.bottom = tk.Frame(self.root, bg=self.BG)
        self.speed = tk.StringVar(value=self.load_settings().get("speed", "Normal") if self.load_settings().get("speed") in SPEEDS else "Normal")
        # deux boutons distincts : aucun mode n'est memorise, "tout ensemble" reste le choix normal
        self.btn_go = tk.Button(self.bottom, text="Coller tout ensemble", bg=self.ACCENT, fg="white",
                                activebackground="#005a9e", activeforeground="white", relief="flat",
                                font=("Segoe UI", 10, "bold"), cursor="hand2", pady=6, command=self.paste_ordered)
        self.btn_go.pack(fill="x", padx=10, pady=(4, 4))
        self.btn_each = tk.Button(self.bottom, text="Envoyer un par un", bg="#107c41", fg="white",
                                  activebackground="#0b5c30", activeforeground="white", relief="flat",
                                  font=("Segoe UI", 10, "bold"), cursor="hand2", pady=6,
                                  command=lambda: self.paste_ordered(separate=True))
        self.btn_each.pack(fill="x", padx=10, pady=(0, 6))
        rowv = tk.Frame(self.bottom, bg=self.BG)
        rowv.pack(fill="x", padx=10, pady=(0, 4))
        tk.Label(rowv, text="Vitesse de collage :", bg=self.BG, fg=self.SUB, font=("Segoe UI", 9)).pack(side="left")
        cbv = ttk.Combobox(rowv, textvariable=self.speed, values=list(SPEEDS), state="readonly", width=16)
        cbv.pack(side="left", padx=6)
        cbv.bind("<<ComboboxSelected>>", lambda e: self.save_settings())
        row = tk.Frame(self.bottom, bg=self.BG)
        row.pack(fill="x", padx=10, pady=(0, 4))
        tk.Label(row, text="Tout ensemble, entre les textes :", bg=self.BG, fg=self.SUB, font=("Segoe UI", 9)).pack(side="left")
        self.sep = tk.StringVar(value="Retour a la ligne")
        ttk.Combobox(row, textvariable=self.sep, values=list(SEPARATORS), state="readonly", width=22).pack(side="left", padx=6)
        row1b = tk.Frame(self.bottom, bg=self.BG)
        row1b.pack(fill="x", padx=10, pady=(0, 4))
        tk.Label(row1b, text="Ordre de collage :", bg=self.BG, fg=self.SUB, font=("Segoe UI", 9)).pack(side="left")
        self.order_mode = tk.StringVar(value=st_order if (st_order := self.load_settings().get("order")) in ORDERS else list(ORDERS)[0])
        cb = ttk.Combobox(row1b, textvariable=self.order_mode, values=list(ORDERS), state="readonly", width=28)
        cb.pack(side="left", padx=6)
        cb.bind("<<ComboboxSelected>>", lambda e: (self.save_settings(), self.refresh()))
        row2 = tk.Frame(self.bottom, bg=self.BG)
        row2.pack(fill="x", padx=10, pady=(0, 10))
        self.btn_del = tk.Button(row2, text="Supprimer", bg="#c42b1c", fg="white", activebackground="#a32014",
                                 activeforeground="white", relief="flat", font=("Segoe UI", 10, "bold"),
                                 cursor="hand2", pady=6, command=self.delete_selected)
        self.btn_del.pack(side="left", fill="x", expand=True)
        tk.Button(row2, text="Annuler", relief="flat", bg=self.HOVER, cursor="hand2", pady=6,
                  command=self.clear_selection).pack(side="left", fill="x", expand=True, padx=(6, 0))

        mid = tk.Frame(self.root, bg=self.BG)
        mid.pack(fill="both", expand=True, padx=(10, 4), pady=6)
        self.canvas = tk.Canvas(mid, bg=self.BG, highlightthickness=0)
        sb = ttk.Scrollbar(mid, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=self.BG)
        self.win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.win, width=e.width))
        self.mid = mid

    def on_enter(self, _e=None):
        if self.multi.get() and self.order:
            self.paste_ordered()
        return "break"

    def ordered_keys(self):
        """Cles selectionnees dans l'ordre de collage choisi."""
        mode = ORDERS[self.order_mode.get()]
        if mode == "clicks":
            return list(self.order)
        keys = [e["key"] for e in self.history if e["key"] in self.order]  # haut -> bas
        return keys if mode == "top" else keys[::-1]

    def show_more(self):
        self.shown += 50
        self.refresh()

    def on_wheel(self, e):
        self.canvas.yview_scroll(-1 if e.delta > 0 else 1, "units")

    def load_settings(self):
        try:
            with open(SETTINGS_FILE, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def save_settings(self):
        try:
            with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump({"multi": self.multi.get(), "order": self.order_mode.get(),
                           "speed": self.speed.get()}, f)
        except Exception:
            pass

    def on_toggle_multi(self):
        self.save_settings()
        self.order = []
        self.refresh()

    def thumb(self, h):
        if h not in self.thumbs:
            try:
                im = Image.open(os.path.join(IMG_DIR, h + ".png"))
                im.thumbnail((300, 110))
                self.thumbs[h] = ImageTk.PhotoImage(im)
            except Exception:
                self.thumbs[h] = None
        return self.thumbs[h]

    def refresh(self):
        multi = self.multi.get()
        y = self.canvas.yview()[0]
        for w in self.inner.winfo_children():
            w.destroy()
        if len(self.thumbs) > 150:  # evite que la memoire gonfle (les cartes viennent d'etre detruites)
            self.thumbs.clear()
        if not self.history:
            tk.Label(self.inner, bg=self.BG, fg=self.SUB, font=("Segoe UI", 10), pady=40,
                     text="Rien ici pour l'instant.\nCopiez du texte ou une image (Ctrl+C)\net ca apparait ici.").pack(fill="x")
        self.cur_order = self.ordered_keys()
        for e in self.history[:self.shown]:  # affichage par paquets pour rester fluide
            self.make_card(e, multi)
        if len(self.history) > self.shown:
            more = tk.Button(self.inner, text=f"Afficher plus ({len(self.history) - self.shown} restants)",
                             relief="flat", bg=self.HOVER, cursor="hand2", pady=6, command=self.show_more)
            more.pack(fill="x", pady=6, padx=(0, 6))
        n = len(self.order)
        if multi:
            self.hint.config(text="Cliquez les elements, puis un bouton. Le numero = ordre de collage.")
            self.bottom.pack(fill="x", side="bottom", before=self.mid)
            self.btn_del.config(text=f"Supprimer {n}" if n else "Supprimer", state="normal" if n else "disabled")
            self.btn_go.config(text=f"Coller tout ensemble ({n})  -  Entree" if n else "Coller tout ensemble",
                               state="normal" if n else "disabled")
            self.btn_each.config(text=f"Envoyer un par un ({n} messages)" if n > 1 else "Envoyer un par un",
                                 state="normal" if n else "disabled")
        else:
            self.hint.config(text="Cliquez sur un element pour le coller.")
            self.bottom.pack_forget()
        self.btn_all.config(text="Tout deselectionner" if self.history and n == len(self.history) else "Tout selectionner")
        self.canvas.update_idletasks()
        self.canvas.yview_moveto(y)

    def make_card(self, e, multi):
        key = e["key"]
        pos = self.cur_order.index(key) + 1 if key in self.cur_order else 0
        selected = bool(pos)
        card = tk.Frame(self.inner, bg=self.CARD, highlightthickness=2,
                        highlightbackground=self.ACCENT if selected else "#dcdcdc", cursor="hand2")
        card.pack(fill="x", pady=3, padx=(0, 6))
        widgets = [card]
        if multi:
            badge = tk.Label(card, width=3, font=("Segoe UI", 10, "bold"),
                             text=str(pos) if selected else "",
                             bg=self.ACCENT if selected else "#e6e6e6", fg="white")
            badge.pack(side="left", fill="y", padx=(0, 6))
            widgets.append(badge)
        body = tk.Frame(card, bg=self.CARD)
        body.pack(side="left", fill="both", expand=True, padx=8, pady=6)
        widgets.append(body)
        if e["t"] == "image":
            t = self.thumb(e["h"])
            lab = tk.Label(body, image=t, bg=self.CARD) if t else tk.Label(body, text="[Image]", bg=self.CARD)
            lab.pack(anchor="w")
        else:
            if e["t"] == "files":
                preview = describe_files(e["paths"])
            else:
                lines = [l.strip() for l in e["v"].strip().splitlines() if l.strip()][:4]
                preview = "\n".join(lines)
                if len(preview) > 160:
                    preview = preview[:157] + "..."
            lab = tk.Label(body, text=preview, bg=self.CARD, fg=self.TXT, font=("Segoe UI", 10),
                           justify="left", anchor="w", wraplength=270)
            lab.pack(anchor="w", fill="x")
        widgets.append(lab)
        x = tk.Label(card, text="✕", bg=self.CARD, fg=self.SUB, font=("Segoe UI", 10), cursor="hand2", padx=8)
        x.pack(side="right", anchor="n", pady=4)
        x.bind("<Button-1>", lambda ev, k=key: (self.delete_one(k), "break")[1])
        x.bind("<Enter>", lambda ev: x.config(fg="#c42b1c"))
        x.bind("<Leave>", lambda ev: x.config(fg=self.SUB))

        def hover(on):
            if selected:
                return
            c = self.HOVER if on else self.CARD
            for w in (card, body, lab, x):
                w.config(bg=c)
        for w in widgets:
            w.bind("<Button-1>", lambda ev, k=key: self.on_card(k))
            w.bind("<Enter>", lambda ev: hover(True))
            w.bind("<Leave>", lambda ev: hover(False))

    def on_card(self, key):
        if self.multi.get():
            if key in self.order:
                self.order.remove(key)
            else:
                self.order.append(key)
            self.refresh()
        else:
            self.order = [key]
            self.paste_ordered()

    # ---------- actions ----------
    def clear_selection(self):
        self.order = []
        self.refresh()

    def delete_selected(self):
        """Supprime seulement les elements selectionnes (sans rien coller)."""
        keys = set(self.order)
        if not keys:
            return
        gone = [e for e in self.history if e["key"] in keys]
        self.history = [e for e in self.history if e["key"] not in keys]
        self.remove_files(gone)
        self.order = []
        self.save()
        self.refresh()

    def delete_one(self, key):
        gone = [e for e in self.history if e["key"] == key]
        self.history = [e for e in self.history if e["key"] != key]
        self.remove_files(gone)
        self.order = [k for k in self.order if k != key]
        self.save()
        self.refresh()

    def toggle_select_all(self):
        """Selectionne tous les elements (active la selection multiple) ; reclic = tout deselectionner."""
        all_keys = [e["key"] for e in self.history]
        if not all_keys:
            return
        if not self.multi.get():
            self.multi.set(True)
            self.save_settings()
        self.order = [] if len(self.order) == len(all_keys) else all_keys
        self.refresh()

    def clear_all(self):
        self.remove_files(self.history)
        self.history, self.order = [], []
        self.save()
        self.refresh()

    def remove_files(self, entries):
        for e in entries:
            if e["t"] == "image":
                self.thumbs.pop(e["h"], None)
                try:
                    os.remove(os.path.join(IMG_DIR, e["h"] + ".png"))
                except OSError:
                    pass

    def paste_ordered(self, separate=False):
        if not self.order:
            return
        by_key = {e["key"]: e for e in self.history}
        items = [by_key[k] for k in self.ordered_keys() if k in by_key]
        sep = None if separate else SEPARATORS[self.sep.get()]
        steps, group = [], []
        if sep is None:
            # "un par un" : chaque element est colle puis envoye avec Entree, le dernier aussi
            for e in items:
                steps.append(self.step_for(e))
                steps.append(("enter", None))
        else:
            # regroupe les textes consecutifs en un seul collage
            for e in items:
                if e["t"] == "text":
                    group.append(e["v"])
                else:
                    if group:
                        steps.append(("text", sep.join(group) + sep))
                        group = []
                    steps.append(self.step_for(e))
            if group:
                steps.append(("text", sep.join(group)))
        self.order = []
        self.busy = True
        self.hide()
        if self.prev_hwnd:
            user32.SetForegroundWindow(self.prev_hwnd)
        self.root.after(SPEEDS[self.speed.get()][4], lambda: self.run_steps(steps))

    def step_for(self, e):
        if e["t"] == "text":
            return ("text", e["v"])
        if e["t"] == "files":
            return ("files", e["paths"])
        return ("image", e["h"])

    def run_steps(self, steps):
        if not steps:
            self.last_seq = user32.GetClipboardSequenceNumber()
            self.busy = False
            return
        kind, data = steps[0]
        if kind == "enter":
            user32.keybd_event(VK_RETURN, 0, 0, 0)
            user32.keybd_event(VK_RETURN, 0, KEYEVENTF_KEYUP, 0)
            self.root.after(SPEEDS[self.speed.get()][2], lambda: self.run_steps(steps[1:]))
            return
        if kind == "text":
            set_text(data)
        elif kind == "files":
            found = [p for p in data if os.path.exists(p)]
            if not found or not set_files(found):
                self.toast("Fichier introuvable (deplace ou supprime)")
                rest = steps[1:]
                if rest and rest[0][0] == "enter":
                    rest = rest[1:]
                self.root.after(50, lambda: self.run_steps(rest))
                return
        else:
            try:
                set_image(Image.open(os.path.join(IMG_DIR, data + ".png")))
            except Exception:
                pass
        self.send_ctrl_v()
        # une image met plus de temps a apparaitre (apercu) avant qu'Entree puisse l'envoyer
        nxt_enter = len(steps) > 1 and steps[1][0] == "enter"
        v = SPEEDS[self.speed.get()]
        wait = v[1] if (kind != "text" and nxt_enter) else (v[0] if nxt_enter else v[3])
        self.root.after(wait, lambda: self.run_steps(steps[1:]))

    def send_ctrl_v(self):
        user32.keybd_event(VK_CONTROL, 0, 0, 0)
        user32.keybd_event(VK_V, 0, 0, 0)
        user32.keybd_event(VK_V, 0, KEYEVENTF_KEYUP, 0)
        user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)

    def hide(self):
        self.root.withdraw()

    def on_focus_out(self, _e):
        # comme Windows+V : la fenetre se ferme quand on clique ailleurs
        def check():
            try:
                if self.root.state() != "withdrawn" and self.root.focus_displayof() is None:
                    self.hide()
            except tk.TclError:
                pass
        self.root.after(200, check)

    def show(self):
        fg = user32.GetForegroundWindow()
        mine = (self.root.winfo_id(), user32.GetParent(self.root.winfo_id()))
        if fg and fg not in mine:
            self.prev_hwnd = fg
        self.shown = 50
        self.refresh()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x = min(max(self.root.winfo_pointerx() - self.W // 2, 0), sw - self.W)
        y = min(max(self.root.winfo_pointery() - 40, 0), sh - self.H - 40)
        self.root.geometry(f"{self.W}x{self.H}+{x}+{y}")
        self.root.deiconify()
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.focus_force()

    # ---------- surveillance du presse-papiers ----------
    def add_entry(self, entry):
        old = [e for e in self.history if e["key"] == entry["key"]]
        self.history = [e for e in self.history if e["key"] != entry["key"]]
        self.history.insert(0, entry)
        if MAX_ITEMS:  # None = illimite
            dropped = self.history[MAX_ITEMS:]
            del self.history[MAX_ITEMS:]
            self.remove_files([e for e in dropped if e["t"] == "image"])
        self.order = [k for k in self.order if any(e["key"] == k for e in self.history)]
        self.save()
        if self.root.state() != "withdrawn":
            self.refresh()

    def read_clipboard(self):
        text, names = read_text_win32()
        if text and "15" not in names:  # 15 = des fichiers copies
            return {"t": "text", "v": text, "key": "t:" + text}
        try:
            img = ImageGrab.grabclipboard()
        except Exception:
            img = None
        if isinstance(img, list):  # fichiers copies : videos, documents, dossiers...
            paths = [p for p in img if os.path.exists(p)]
            img = None
            if len(paths) == 1:  # une seule image (ex. Phone Link) : on garde l'image elle-meme
                try:
                    with Image.open(paths[0]) as im:
                        if im.format in ("PNG", "JPEG", "BMP", "WEBP"):
                            img = im.copy()
                except Exception:
                    pass
            if paths and img is None:
                return {"t": "files", "paths": paths, "key": "f:" + "|".join(paths)}
        if text:
            return {"t": "text", "v": text, "key": "t:" + text}
        if not isinstance(img, Image.Image):
            img = read_image_raw(names)
        if not isinstance(img, Image.Image) and self.retries >= 4:
            log_debug("non lu, formats: " + ", ".join(names))
        if not isinstance(img, Image.Image):
            return None
        if isinstance(img, Image.Image):
            buf = io.BytesIO()
            img.save(buf, "PNG")
            data = buf.getvalue()
            h = hashlib.sha1(data).hexdigest()
            path = os.path.join(IMG_DIR, h + ".png")
            if not os.path.exists(path):
                with open(path, "wb") as f:
                    f.write(data)
            return {"t": "image", "h": h, "key": "i:" + h}
        return None

    def poll(self):
        try:
            if not self.busy:
                seq = user32.GetClipboardSequenceNumber()
                if seq != self.last_seq:
                    entry = self.read_clipboard()
                    if entry:
                        self.last_seq, self.retries = seq, 0
                        self.add_entry(entry)
                    elif self.retries < 5:
                        # presse-papiers peut-etre verrouille par une autre appli : on reessaie
                        self.retries += 1
                    else:
                        self.last_seq, self.retries = seq, 0
        finally:
            self.root.after(POLL_MS, self.poll)

    def check_hotkeys(self):
        """Verifie les raccourcis toutes les 30 ms (reactif, sans attendre le cycle du presse-papiers)."""
        try:
            while True:
                try:
                    hid = self.hotkey_q.get_nowait()
                except queue.Empty:
                    break
                if hid in (3, 4, 5):
                    self.take_screenshot()
                else:
                    self.show()
        finally:
            self.root.after(30, self.check_hotkeys)

    def store_image(self, img):
        buf = io.BytesIO()
        img.save(buf, "PNG")
        data = buf.getvalue()
        h = hashlib.sha1(data).hexdigest()
        path = os.path.join(IMG_DIR, h + ".png")
        if not os.path.exists(path):
            with open(path, "wb") as f:
                f.write(data)
        return {"t": "image", "h": h, "key": "i:" + h}, data

    def take_screenshot(self):
        """Capture tout l'ecran : fichier dans Images/Screenshots, historique, presse-papiers."""
        if self.busy:
            return
        if self.root.state() != "withdrawn":
            self.hide()
            self.root.update()
            time.sleep(0.15)
        try:
            img = ImageGrab.grab(all_screens=True).convert("RGB")
        except Exception as e:
            log_debug(f"capture impossible: {e}")
            return
        entry, data = self.store_image(img)
        try:
            with open(next_screenshot_path(), "wb") as f:
                f.write(data)
        except OSError as e:
            log_debug(f"sauvegarde capture impossible: {e}")
        self.add_entry(entry)
        if set_image(img):
            self.last_seq = user32.GetClipboardSequenceNumber()  # evite un doublon dans l'historique
        self.toast("Capture enregistree")

    def toast(self, text):
        t = tk.Toplevel(self.root)
        t.overrideredirect(True)
        t.attributes("-topmost", True)
        tk.Label(t, text="  " + text + "  ", bg="#1b1b1b", fg="white", font=("Segoe UI", 11), pady=8).pack()
        t.update_idletasks()
        t.geometry(f"+{self.root.winfo_screenwidth() - t.winfo_width() - 24}+24")
        t.after(1100, t.destroy)

    def hotkey_thread(self):
        # Win+J (court, libre dans Windows) et Ctrl+Alt+V (ancien raccourci, garde en secours)
        # ids 3 et 4 = capture d'ecran : PrtSc (une seule touche) et Ctrl+Alt+S
        combos = [(MOD_WIN, VK_J, "Win+J"), (MOD_CONTROL | MOD_ALT, VK_V, "Ctrl+Alt+V"),
                  (0, VK_SNAPSHOT, "PrtSc"), (MOD_CONTROL | MOD_ALT, 0x53, "Ctrl+Alt+S"),
                  (MOD_WIN, 0x59, "Win+Y")]  # id 5 = capture d'ecran a 2 touches
        ok = 0
        for i, (mod, vk, label) in enumerate(combos, 1):
            if user32.RegisterHotKey(None, i, mod | MOD_NOREPEAT, vk):
                ok += 1
            else:
                print(f"Impossible d'enregistrer {label} (deja utilise ?)")
        if not ok:
            return
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == WM_HOTKEY:
                self.hotkey_q.put(int(msg.wParam))

    # ---------- sauvegarde ----------
    def load(self):
        try:
            with open(DATA_FILE, encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            return []
        out = []
        for e in data:
            if e.get("t") == "text" and isinstance(e.get("v"), str):
                e["key"] = "t:" + e["v"]
                out.append(e)
            elif e.get("t") == "image" and os.path.exists(os.path.join(IMG_DIR, str(e.get("h")) + ".png")):
                e["key"] = "i:" + e["h"]
                out.append(e)
            elif e.get("t") == "files" and e.get("paths"):
                e["key"] = "f:" + "|".join(e["paths"])
                out.append(e)
        return out[:MAX_ITEMS] if MAX_ITEMS else out

    def save(self):
        """Sauvegarde differee : plusieurs copies rapprochees = une seule ecriture disque."""
        if not getattr(self, "_save_pending", False):
            self._save_pending = True
            self.root.after(1000, self.save_now)

    def save_now(self):
        self._save_pending = False
        tmp = DATA_FILE + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump([{k: v for k, v in e.items() if k != "key"} for e in self.history], f, ensure_ascii=False)
            os.replace(tmp, DATA_FILE)  # ecriture atomique : jamais de fichier a moitie ecrit
        except Exception:
            pass


if __name__ == "__main__":
    import traceback
    # Si l'appli plante, on note l'erreur et on la relance (jusqu'a 20 fois) au lieu de mourir en silence.
    for _ in range(20):
        try:
            app = App()
            app.root.report_callback_exception = lambda *a: log_debug("erreur: " + "".join(traceback.format_exception(*a)))
            app.root.mainloop()
            break
        except Exception:
            log_debug("PLANTAGE: " + traceback.format_exc())
            time.sleep(2)
