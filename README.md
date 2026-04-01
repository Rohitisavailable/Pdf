# PDF Session Reader (Python Desktop)

This project is now a Python desktop PDF reader.

Features:

- Open and read local PDF files
- Go to previous and next pages
- Zoom in and zoom out
- Restore your last session (same file, page, and zoom)

## Requirements

- Python 3.10+

## Setup

1. Open this folder in VS Code.
2. Install Python packages:

```bash
pip install -r requirements.txt
```

## Run

```bash
python pdf_reader.py
```

## Keyboard Shortcuts

- Right Arrow: Next page
- Left Arrow: Previous page
- `+` or `=`: Zoom in
- `-`: Zoom out

## Session Storage

The reader saves your last state to:

- Windows: `%USERPROFILE%\\.pdf_session_reader.json`

On next launch, if the saved PDF path still exists, it reopens at the same page and zoom.
