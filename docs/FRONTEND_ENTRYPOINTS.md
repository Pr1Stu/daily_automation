# Frontend entry points

The primary frontend is now the macOS-friendly local browser UI:

```powershell
python launcher.py start
```

or:

```powershell
python app.py
```

CEF is kept as an optional shell over the same local HTTP UI:

```powershell
python app.py --shell cef
```

Windows helper:

```text
scripts\windows\启动网页端.bat
```

The Tkinter UI is kept as an optional fallback interface:

```powershell
python gui_app.py
```

Backend task commands remain unchanged:

```powershell
python daily_assistant.py all
python daily_assistant.py crawl
python daily_assistant.py remind
```

Do not point "启动网页端" scripts at the Tkinter executable. The browser UI,
optional CEF shell, and Tkinter GUI are separate entry points over the same
backend and runtime data.
