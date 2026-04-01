# PDF Session Reader

A feature-rich Python desktop PDF reader with text-to-speech, highlighting, and session persistence.

## Features

**Core Reading**
- Open and manage multiple PDF files in a left sidebar library
- Navigate pages with Previous/Next buttons, arrow keys, Page Up/Page Down
- Jump directly to any page with the page number input
- Zoom in/out with controls or keyboard shortcuts
- Auto-fit page to viewer
- Click interactive table-of-contents links to jump to sections
- Mouse wheel scrolling with automatic page transitions

**Text-to-Speech (TTS)**
- Speak Page button to read entire page aloud
- Pause/Resume to stop and continue from last spoken sentence
- Adjustable speaking rate (120-260 words per minute with slider)
- Auto-stop speech when navigating pages or switching PDFs

**Visual Feedback**
- Yellow highlight border shows which text sentence is currently being read
- Highlight updates in real-time as TTS progresses
- Automatic cleanup on stop or page change

**Session Management**
- Remembers last opened PDFs and their individual page/zoom states
- Restores your entire library on app launch
- Restores last active PDF with its saved position

## Requirements

- Python 3.10+
- Windows/Mac/Linux

## Setup

1. Install dependencies:

```bash
pip install -r requirements.txt
```

## Run

**From Python:**
```bash
python pdf_reader.py
```

**From Executable (Windows):**
- Double-click `dist/PDFSessionReader.exe`

## Keyboard Shortcuts

| Action | Shortcut |
|--------|----------|
| Next page | Right Arrow |
| Previous page | Left Arrow |
| Zoom in | `+` or `=` |
| Zoom out | `-` |
| Page Down | Page Down key |
| Page Up | Page Up key |
| Speak page | Speak Page button |
| Pause/Resume | Pause button |

## Controls Guide

**Library Panel (Left)**
- Click "Add" to open PDF file dialog
- Select multiple files at once
- Click any PDF in list to switch to it

**Toolbar (Top)**
- Add PDF(s): Open file dialog for new PDFs
- Previous / Next: Navigate pages
- − Zoom / + Zoom: Adjust zoom level
- Fit: Auto-scale page to fit viewer
- Reset: Return to first page with fit zoom
- Page input: Type page number and press Go or Enter
- Speak Page: Start reading current page
- Pause / Resume: Toggle pause state during speech
- Rate slider: Adjust TTS speaking speed

**Canvas**
- Mouse wheel: Scroll within page, auto-advance to next/previous at boundaries
- Left-click links: Jump to linked content (if PDF has internal links)

## Session Storage

The reader saves your library and position to:
- Windows: `%USERPROFILE%\.pdf_session_reader.json`
- Mac/Linux: `~/.pdf_session_reader.json`

State includes:
- All open PDF paths
- Current active PDF
- Page number and zoom for each PDF

Automatically restored on next launch if files still exist.

## Troubleshooting

**TTS not working?**
- Check Windows Text-to-Speech settings (Settings > Ease of Access > Speech)
- Ensure your system has a default voice configured

**Highlighting not visible?**
- Works best on PDFs with selectable text
- Scanned image-only PDFs may not show highlights (consider OCR)

**PDF won't open?**
- Verify file is a valid PDF
- Check file permissions
- Try with a different PDF to isolate the issue

## Dependencies

See `requirements.txt` for exact versions:
- `pypdfium2` - PDF rendering
- `PyMuPDF (fitz)` - PDF text extraction and link detection
- `pyttsx3` - Offline text-to-speech
- `Pillow` - Image handling

