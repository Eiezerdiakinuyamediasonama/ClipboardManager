# ClipboardManager

A Windows clipboard history for **text, images and files** (documents, audio, videos, folders), with **one-key screenshots** and a way to **paste several items at once, in the order I choose**. Written in Python with the help of Claude (AI).

## See it working

<img src="docs/demo.gif" width="640" alt="The clipboard window: items numbered 1 to 5 in click order, speed and order menus, then everything pasted into a chat">

*A real run (sped up 1.5×): I open the history, tick "Sélection multiple" and click items (my resume file, a link, screenshots, an audio file). Each gets a number showing the paste order. I check the speed and order menus, then click one button and everything is pasted into the chat for me. My contacts and phone number are cut out, and a private link is blurred for a few seconds.*

## Why I built it

I work with AI chats (Claude, ChatGPT) all day, and I constantly move things into them: screenshots of my screen, error messages, links, bits of text. Windows didn't make that easy:

- **Windows' clipboard (Ctrl+V) only keeps the last thing you copied.** Copy something new and the previous one is gone.
- **Windows' own history (Win+V) can only paste one item at a time.** To send 5 screenshots and 3 texts, I had to open it, pick one, paste, and repeat 8 times.
- **Taking a screenshot of my PC took several steps:** open the Snipping Tool or press a key, then find the file, then copy it, then paste it.
- **The order mattered.** When I explain a problem to an AI, I want "screenshot 1, then my question, then screenshot 2", not a random mix.

So I built my own tool: **everything I copy or capture is kept, and I can send a whole batch, in the right order, with one click.**

## What it does

- **Full history of everything you copy**: text, images, and **files** copied in File Explorer (documents, audio, videos, whole folders), saved on disk, so it's still there after a restart (unlimited by default; a limit can be set).
- **Open it anywhere with Win+J** (or Ctrl+Alt+V). It closes when you click elsewhere or press Esc, like Windows' own Win+V.
- **Click an item: it's pasted right away** in the window you were using.
- **Files show as cards** with their type, name and size, for example `[Fichier] Resume.docx (37 Ko)` or `[Video] clip.mp4 (2.5 Mo)`. Clicking the card pastes the real file, like a Ctrl+C / Ctrl+V in File Explorer. Several files copied together stay on one card. Only the file's **location** is kept, not a copy, so if you move or delete the original, the tool says "Fichier introuvable" and skips it. It also has to be a **real file on the PC**: a video or voice message copied from inside an app (like WhatsApp) may not be handed over by Windows as a file, so the tool won't catch it. Save it to the PC first, then copy it in File Explorer.
- **Multiple selection:** tick "Sélection multiple", click several items (texts, images and/or files). Each gets a **number (1, 2, 3…)** showing the paste order. Then pick one of two buttons:
  - **"Coller tout ensemble"** (or Enter): pastes everything into the message box, **without sending**, so I can check it first.
  - **"Envoyer un par un"**: pastes each item and presses **Enter after each one, the last one included**, so in a chat every item becomes its own sent message.
- **Paste order:** the order of my clicks, top to bottom, or bottom to top.
- **Paste speed:** Fast, Normal or Careful (slow). Images and files take longer to appear in a chat before they can be sent, so the tool waits longer after them.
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
| Enter | In "Sélection multiple" mode, pastes all the numbered items together without sending (same as "Coller tout ensemble") |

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
| Clipboard watcher | Checks the Windows clipboard every 0.4 s and saves anything new (text, image, or copied files) to the history |
| Global hotkeys | Registers Win+J / Ctrl+Alt+V (open) and PrtSc / Ctrl+Alt+S / Win+Y (screenshot) with Windows |
| Paste engine | Puts each item back on the clipboard (text, image, or the files themselves), then simulates Ctrl+V (and Enter, for "Envoyer un par un") in the previous window, with small delays |
| Storage | History in `%APPDATA%\clipboard_manager\history.json`, images as PNG files next to it. For copied files, only their location is saved |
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

How the Windows clipboard works underneath (text, image and file formats), registering global keyboard shortcuts, simulating key presses, building a small desktop window in Python (Tkinter), saving data to disk, and timing problems: pasting too fast into a chat makes images get lost, so the tool needed adjustable delays.
