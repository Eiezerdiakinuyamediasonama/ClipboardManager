# ClipboardManager

A Windows clipboard history for **text and images**, with **one-key screenshots** and a way to **paste several items at once, in the order I choose**. Written in Python with the help of Claude (AI).

## See it working

<img src="docs/batch-paste.gif" width="640" alt="Several clipboard items pasted one after another into a chat, each as its own message">

*A batch paste in "one message per item" mode: I selected several screenshots and texts in the history, clicked "Coller", and the tool pasted them into the chat one after another, each as its own message, at its own speed. The content is blurred on purpose because these were my personal messages.*

## Why I built it

I work with AI chats (Claude, ChatGPT) all day, and I constantly move things into them: screenshots of my screen, error messages, links, bits of text. Windows didn't make that easy:

- **Windows' clipboard (Ctrl+V) only keeps the last thing you copied.** Copy something new and the previous one is gone.
- **Windows' own history (Win+V) can only paste one item at a time.** To send 5 screenshots and 3 texts, I had to open it, pick one, paste, and repeat 8 times.
- **Taking a screenshot of my PC took several steps:** open the Snipping Tool or press a key, then find the file, then copy it, then paste it.
- **The order mattered.** When I explain a problem to an AI, I want "screenshot 1, then my question, then screenshot 2", not a random mix.

So I built my own tool: **everything I copy or capture is kept, and I can send a whole batch, in the right order, with one click.**

## What it does

- **Full history of everything you copy**, text **and** images, saved on disk, so it's still there after a restart (unlimited by default; a limit can be set).
- **Open it anywhere with Win+J** (or Ctrl+Alt+V). It closes when you click elsewhere or press Esc, like Windows' own Win+V.
- **Click an item: it's pasted right away** in the window you were using.
- **Multiple selection:** tick "Sélection multiple", click several items (texts and/or images). Each gets a **number (1, 2, 3…)** showing the paste order. Then click **"Coller"** and they're all pasted for you, one after the other.
- **Paste order:** the order of my clicks, top to bottom, or bottom to top.
- **"One message per item" mode:** in a chat, it presses **Enter between items** so each one becomes its own message, but **never after the last one**, so I always check before sending.
- **Paste speed:** Fast, Normal or Careful (slow). Images take longer to appear in a chat before they can be sent, so the tool waits longer after an image.
- **Separator between texts** (new line, space, nothing, blank line) when several texts are pasted together.
- **Screenshots straight to the clipboard: Win+Y** (also PrtSc or Ctrl+Alt+S). See below.
- **Delete** one item (its cross), a selection, or everything.

## Keyboard shortcuts, and why I chose them

| Shortcut | What it does |
| --- | --- |
| **Win+J** | Opens the clipboard history |
| Ctrl+Alt+V | Also opens the history (my first shortcut, kept as a backup) |
| **Win+Y** | Screenshot of the whole screen, straight to the clipboard |
| PrtSc | Same screenshot, one key |
| Ctrl+Alt+S | Same screenshot (my first screenshot shortcut, kept as a backup) |
| Esc, or clicking elsewhere | Closes the history window |
| Enter | In "Sélection multiple" mode, pastes all the numbered items (same as the "Coller" button) |

**Why two shortcuts for the same thing?** My first versions used **Ctrl+Alt+V** to open the history and **Ctrl+Alt+S** for screenshots. They worked, but they need **three keys pressed at the same time**, which is slow and awkward for something I do all day. So I added shorter, **two-key** shortcuts: **Win+J** to open the history and **Win+Y** for screenshots. I chose them because Windows doesn't already use them. I kept the old three-key shortcuts as backups, in case another app takes Win+J or Win+Y.

**PrtSc** is the screenshot key Windows already has. When my tool is running, it registers PrtSc too, so it does the same as Win+Y: whole screen, straight to the clipboard, saved in the history. On some Windows 11 PCs, Windows keeps PrtSc for its own Snipping Tool (Settings > Accessibility > Keyboard > "Use the Print screen key to open screen capture"). In that case PrtSc opens Windows' tool instead, and Win+Y is the reliable way.

## My favorite part: Win+Y, a screenshot ready to paste in one move

After the clipboard history worked, I added my own shortcut: **Win+Y**.

1. I press **Win+Y** on any screen.
2. The tool captures the whole screen and puts the image **directly on the clipboard**. A small "Capture enregistrée" message confirms it.
3. I go wherever I want (a chat, an email, a document) and press **Ctrl+V**. The screenshot is pasted.

I don't even have to open the clipboard window (Win+J). The capture is also saved in `Pictures\Screenshots` and kept in the history, so I can find it again later.

**Compared with Windows' own way:**

| Windows (Win+Shift+S) | My tool (Win+Y) |
| --- | --- |
| Press the shortcut, then **drag to select an area** (or pick full screen) | Press Win+Y. That's it, the whole screen is captured |
| Often opens the Snipping Tool or a notification to click | Nothing to click |
| Then paste with Ctrl+V | Then paste with Ctrl+V |
| Not kept in a history you can reuse | Kept in the history with everything else I copied |

**2 keys, then paste.** It's the same idea as my [ScreenshotButton](https://github.com/Eiezerdiakinuyamediasonama/ScreenshotButton) app for my phone: cut every extra step out of a task I do dozens of times a day.

## How it works

| Part | What it does |
| --- | --- |
| Clipboard watcher | Checks the Windows clipboard every 0.4 s and saves anything new (text or image) to the history |
| Global hotkeys | Registers Win+J / Ctrl+Alt+V (open) and PrtSc / Ctrl+Alt+S / Win+Y (screenshot) with Windows |
| Paste engine | Puts each item back on the clipboard, then simulates Ctrl+V (and Enter, if chosen) in the previous window, with small delays |
| Storage | History in `%APPDATA%\clipboard_manager\history.json`, images as PNG files next to it |
| Window | A small Tkinter window with image thumbnails, numbers for the order, and buttons |

## Install and run

Requirements: Windows 10/11 and Python 3.

1. Install the one library it needs:
   ```
   pip install pillow
   ```
2. Double-click **`Lancer.bat`** (it starts the tool in the background), or run:
   ```
   python clipboard_manager.py
   ```
3. Press **Win+J** to open the history, or **PrtSc** to take a screenshot.

To start it with Windows, put a shortcut to `Lancer.bat` in the Startup folder (`Win+R`, then type `shell:startup`).

## What I learned

How the Windows clipboard works underneath (text and image formats), registering global keyboard shortcuts, simulating key presses, building a small desktop window in Python (Tkinter), saving data to disk, and timing problems: pasting too fast into a chat makes images get lost, so the tool needed adjustable delays.
