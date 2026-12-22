# JV Switch Access

A free on-screen keyboard and mouse for Windows that you work with **one switch**.
It was designed by someone who types with a single knee switch every day, and built with Claude.

The keyboard stays hidden until you press your switch. Then it lights up a row, a group and a key
in turn. Press your switch when the one you want is lit.

## What it can do
- **Letters:** ABC order in small groups, with 5 word guesses that learn the words you use, spelling fixes
  and automatic capitals
- **Mouse:** move, click, double-click, right-click, drag and scroll. It slows down near small buttons
- **Numbers, arrow keys, Ctrl, Alt and Shift**
- **Office shortcuts:** copy, paste, undo, bold, print, and keys that open Word, Outlook, Excel, Chrome and Files
- **Snips:** take a picture of the screen, a window or a box
- **Power:** shut down or restart (it asks "Are you sure?" first)
- **Settings:** scan speed, sizes, position, mouse speed and more, all changed with your switch

## What switch does it need?
Any one of these:
- A switch or switch interface that Windows sees as a **game controller**. It uses **Button 1**.
  It was made with the Swifty from Origin Instruments.
- A switch interface that can send the **Pause/Break** key.

Only one switch is needed. Scanning is automatic.

## Installing
Download `JV-Switch-Access-Setup-1.2.exe` from **Releases** on this project's GitHub page and run it.
Windows may say the publisher is unknown, because the installer isn't signed.

Setup first asks if it should also work in programs that run as administrator:
- **No:** it works in regular programs, and needs no administrator permission.
- **Yes:** it works in administrator programs too. Windows asks for permission once, during setup, so
  you may need someone to press Yes. Your Windows account needs to be an administrator.

To change your answer from No to Yes later, run the installer again.

To try it without a switch, press the **Pause** key on a regular keyboard.

**Please keep your usual way of typing ready** until you know this works well for you.

## Closing or removing it
Right-click its icon by the clock to close it. Remove it in Windows Settings, under Apps.

## Your privacy
- It makes **no network connections**. It doesn't check for updates, so look on GitHub for new versions.
- To guess words, it saves words you type, in plain files, in the `JV Switch Access` folder in your
  user folder. That can include things like names. Delete that folder to erase them.
- It doesn't save what you type in password boxes it recognizes. Some programs don't say when a box is
  for a password, so letters typed there could still be saved.

## Limits
- It works in programs that run as administrator only if you choose Yes during setup.
- It can't type on the Windows sign-in screen.
- The word guesses are in English.

## License
Free and open source under the MIT License, with no warranty. It isn't a medical device. The parts
it uses have their own licenses, listed in `THIRD-PARTY.txt`.

## Building it
You need Windows, Python 3.14 and Inno Setup 6.
```
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m PyInstaller --noconfirm jv_switch_access.spec
"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" installer.iss
```
The installer is written to `dist`.
