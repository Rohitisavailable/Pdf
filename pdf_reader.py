import json
from pathlib import Path
import re
import threading
import tkinter as tk
from tkinter import filedialog, messagebox

import fitz
import pypdfium2 as pdfium
import pyttsx3
from PIL import ImageTk


SESSION_FILE = Path.home() / ".pdf_session_reader.json"
MIN_ZOOM = 0.5
MAX_ZOOM = 3.0
ZOOM_STEP = 0.2
RENDER_QUALITY = 2.0
PAGE_PADDING = 16
DEFAULT_TTS_RATE = 180


class PdfReaderApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("PDF Session Reader")
        self.root.geometry("1000x740")
        self.root.minsize(700, 500)

        self.pdf_doc = None
        self.pdf_path = None
        self.page_index = 0
        self.zoom = 1.0
        self.photo_image = None
        self.canvas_image_id = None
        self.library_paths: list[Path] = []
        self.file_states: dict[str, dict[str, float | int]] = {}
        self.doc_cache: dict[str, pdfium.PdfDocument] = {}
        self.fitz_doc_cache: dict[str, fitz.Document] = {}
        self.page_link_regions: list[tuple[tuple[float, float, float, float], int]] = []
        self.tts_enabled = False
        self.tts_engine = None
        self.tts_thread: threading.Thread | None = None
        self.tts_lock = threading.Lock()
        self.tts_rate = DEFAULT_TTS_RATE
        self.tts_sentences: list[str] = []
        self.tts_sentence_index = 0
        self.tts_is_paused = False
        self.tts_stop_event = threading.Event()
        self.tts_sentence_rects: list[tuple[float, float, float, float]] = []
        self.canvas_highlight_id = None

        self._init_tts_engine()

        self._build_ui()
        self._set_controls_enabled(False)
        self._bind_shortcuts()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self._restore_last_session()

    def _build_ui(self) -> None:
        container = tk.Frame(self.root, padx=12, pady=12)
        container.pack(fill="both", expand=True)

        controls = tk.Frame(container)
        controls.pack(fill="x")

        self.open_button = tk.Button(controls, text="Add PDF(s)", command=self._open_pdf_dialog, width=12)
        self.open_button.pack(side="left")

        self.prev_button = tk.Button(controls, text="Previous", command=self._go_previous, width=10)
        self.prev_button.pack(side="left", padx=(10, 0))

        self.next_button = tk.Button(controls, text="Next", command=self._go_next, width=10)
        self.next_button.pack(side="left", padx=(8, 0))

        self.zoom_out_button = tk.Button(controls, text="- Zoom", command=lambda: self._adjust_zoom(-ZOOM_STEP), width=10)
        self.zoom_out_button.pack(side="left", padx=(14, 0))

        self.zoom_in_button = tk.Button(controls, text="+ Zoom", command=lambda: self._adjust_zoom(ZOOM_STEP), width=10)
        self.zoom_in_button.pack(side="left", padx=(8, 0))

        self.fit_button = tk.Button(controls, text="Fit", command=self._fit_current_page, width=10)
        self.fit_button.pack(side="left", padx=(8, 0))

        self.reset_view_button = tk.Button(controls, text="Reset", command=self._reset_view, width=10)
        self.reset_view_button.pack(side="left", padx=(8, 0))

        self.page_label = tk.Label(controls, text="Page")
        self.page_label.pack(side="left", padx=(14, 4))

        self.page_entry = tk.Entry(controls, width=8)
        self.page_entry.pack(side="left")
        self.page_entry.bind("<Return>", self._on_jump_enter)

        self.jump_button = tk.Button(controls, text="Go", command=self._jump_to_page, width=6)
        self.jump_button.pack(side="left", padx=(6, 0))

        self.speak_button = tk.Button(controls, text="Speak Page", command=self._speak_current_page, width=11)
        self.speak_button.pack(side="left", padx=(14, 0))

        self.pause_button = tk.Button(controls, text="Pause", command=self._toggle_pause_tts, width=8)
        self.pause_button.pack(side="left", padx=(6, 0))

        self.stop_speak_button = tk.Button(controls, text="Stop", command=self._stop_speaking, width=8)
        self.stop_speak_button.pack(side="left", padx=(6, 0))

        self.rate_label = tk.Label(controls, text="Rate")
        self.rate_label.pack(side="left", padx=(10, 4))

        self.rate_scale = tk.Scale(
            controls,
            from_=120,
            to=260,
            orient="horizontal",
            resolution=5,
            length=120,
            showvalue=False,
            command=self._on_tts_rate_change,
        )
        self.rate_scale.set(self.tts_rate)
        self.rate_scale.pack(side="left")

        if not self.tts_enabled:
            self.speak_button.configure(state=tk.DISABLED)
            self.pause_button.configure(state=tk.DISABLED)
            self.stop_speak_button.configure(state=tk.DISABLED)
            self.rate_scale.configure(state=tk.DISABLED)

        self.status_var = tk.StringVar(value="No PDF loaded")
        status_label = tk.Label(container, textvariable=self.status_var, anchor="w", pady=8)
        status_label.pack(fill="x")

        main_frame = tk.Frame(container)
        main_frame.pack(fill="both", expand=True)

        library_frame = tk.LabelFrame(main_frame, text="PDF Library", padx=8, pady=8)
        library_frame.grid(row=0, column=0, sticky="nsw", padx=(0, 10))

        library_actions = tk.Frame(library_frame)
        library_actions.pack(fill="x", pady=(0, 8))

        self.add_button = tk.Button(library_actions, text="Add", command=self._open_pdf_dialog, width=8)
        self.add_button.pack(side="left")

        self.library_listbox = tk.Listbox(library_frame, width=34, height=24, exportselection=False)
        library_scroll = tk.Scrollbar(library_frame, orient="vertical", command=self.library_listbox.yview)
        self.library_listbox.configure(yscrollcommand=library_scroll.set)
        self.library_listbox.pack(side="left", fill="y")
        library_scroll.pack(side="left", fill="y")

        self.library_listbox.bind("<<ListboxSelect>>", self._on_library_select)

        viewer_frame = tk.Frame(main_frame, bd=1, relief="sunken")
        viewer_frame.grid(row=0, column=1, sticky="nsew")

        main_frame.rowconfigure(0, weight=1)
        main_frame.columnconfigure(1, weight=1)

        self.canvas = tk.Canvas(viewer_frame, bg="#202124", highlightthickness=0)
        v_scroll = tk.Scrollbar(viewer_frame, orient="vertical", command=self.canvas.yview)
        h_scroll = tk.Scrollbar(viewer_frame, orient="horizontal", command=self.canvas.xview)

        self.canvas.configure(yscrollcommand=v_scroll.set, xscrollcommand=h_scroll.set)

        self.canvas.grid(row=0, column=0, sticky="nsew")
        v_scroll.grid(row=0, column=1, sticky="ns")
        h_scroll.grid(row=1, column=0, sticky="ew")

        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind("<Button-4>", self._on_mousewheel)
        self.canvas.bind("<Button-5>", self._on_mousewheel)
        self.canvas.bind("<Button-1>", self._on_canvas_click)

        viewer_frame.rowconfigure(0, weight=1)
        viewer_frame.columnconfigure(0, weight=1)

    def _bind_shortcuts(self) -> None:
        self.root.bind("<Right>", lambda _: self._go_next())
        self.root.bind("<Left>", lambda _: self._go_previous())
        self.root.bind("<plus>", lambda _: self._adjust_zoom(ZOOM_STEP))
        self.root.bind("<equal>", lambda _: self._adjust_zoom(ZOOM_STEP))
        self.root.bind("<minus>", lambda _: self._adjust_zoom(-ZOOM_STEP))
        self.root.bind("<Next>", self._on_page_down)
        self.root.bind("<Prior>", self._on_page_up)

    def _set_controls_enabled(self, enabled: bool) -> None:
        state = tk.NORMAL if enabled else tk.DISABLED
        self.prev_button.configure(state=state)
        self.next_button.configure(state=state)
        self.zoom_out_button.configure(state=state)
        self.zoom_in_button.configure(state=state)
        self.fit_button.configure(state=state)
        self.reset_view_button.configure(state=state)
        self.page_entry.configure(state=state)
        self.jump_button.configure(state=state)
        tts_state = state if self.tts_enabled else tk.DISABLED
        self.speak_button.configure(state=tts_state)
        self.pause_button.configure(state=tts_state)
        self.stop_speak_button.configure(state=tts_state)
        self.rate_scale.configure(state=tts_state)

    def _init_tts_engine(self) -> None:
        try:
            probe_engine = pyttsx3.init()
            probe_engine.setProperty("rate", self.tts_rate)
            probe_engine.stop()
            self.tts_engine = None
            self.tts_enabled = True
        except Exception:
            self.tts_engine = None
            self.tts_enabled = False

    def _on_tts_rate_change(self, value: str) -> None:
        try:
            self.tts_rate = int(float(value))
        except ValueError:
            return

        if self.tts_enabled and self.tts_engine is not None:
            try:
                self.tts_engine.setProperty("rate", self.tts_rate)
            except Exception:
                pass

    def _get_current_page_text(self) -> str:
        if not self.pdf_path:
            return ""

        fitz_doc = self._get_fitz_document(self.pdf_path)
        if fitz_doc is None or self.page_index >= len(fitz_doc):
            return ""

        try:
            page = fitz_doc.load_page(self.page_index)
            return page.get_text("text").strip()
        except Exception:
            return ""

    def _split_text_for_tts(self, text: str) -> list[str]:
        normalized = re.sub(r"\s+", " ", text).strip()
        if not normalized:
            return []

        pieces = re.split(r"(?<=[.!?])\s+", normalized)
        chunks = [piece.strip() for piece in pieces if piece.strip()]
        return chunks or [normalized]

    def _build_sentence_highlight_map(self, text: str) -> list[tuple[float, float, float, float]]:
        """Extract bounding boxes for sentences by matching text blocks on the page."""
        if not self.pdf_path or not self.tts_sentences:
            return []

        fitz_doc = self._get_fitz_document(self.pdf_path)
        if fitz_doc is None or self.page_index >= len(fitz_doc):
            return []

        try:
            fitz_page = fitz_doc.load_page(self.page_index)
            rects = []
            
            # Get all text blocks with their coordinates
            blocks = fitz_page.get_text("blocks")
            
            for sentence in self.tts_sentences:
                found = False
                # Search through text blocks for matching content
                for block in blocks:
                    if len(block) >= 4:
                        block_text = block[4] if len(block) > 4 else ""
                        # Simple substring match
                        if sentence[:20] in block_text or block_text in sentence:
                            # Found a matching block, use its bounding box
                            x0, y0, x1, y1 = block[:4]
                            # Scale to match current zoom and rendering
                            scaled_rect = (
                                x0 * self.zoom * RENDER_QUALITY,
                                y0 * self.zoom * RENDER_QUALITY,
                                x1 * self.zoom * RENDER_QUALITY,
                                y1 * self.zoom * RENDER_QUALITY,
                            )
                            rects.append(scaled_rect)
                            found = True
                            break
                
                if not found:
                    # No match, use empty rect
                    rects.append((0, 0, 0, 0))

            return rects
        except Exception:
            return []

    def _draw_sentence_highlight(self) -> None:
        """Draw a highlight box around the currently spoken sentence."""
        if not hasattr(self, "canvas_image_id") or self.canvas_image_id is None:
            return
        
        # Clear old highlight first
        if self.canvas_highlight_id is not None:
            self.canvas.delete(self.canvas_highlight_id)
            self.canvas_highlight_id = None

        if not (0 <= self.tts_sentence_index < len(self.tts_sentence_rects)):
            return

        rect = self.tts_sentence_rects[self.tts_sentence_index]
        x0, y0, x1, y1 = rect

        # Skip empty/invalid rects
        if x0 == x1 == y0 == y1 == 0 or x0 >= x1 or y0 >= y1:
            return

        try:
            # Get image canvas position
            image_coords = self.canvas.coords(self.canvas_image_id)
            if not image_coords or len(image_coords) < 2:
                return

            image_x, image_y = image_coords[0], image_coords[1]
            canvas_x0 = image_x + x0
            canvas_y0 = image_y + y0
            canvas_x1 = image_x + x1
            canvas_y1 = image_y + y1

            # Draw new highlight with yellow border
            self.canvas_highlight_id = self.canvas.create_rectangle(
                canvas_x0, canvas_y0, canvas_x1, canvas_y1,
                outline="#FFD700", width=2, fill=""
            )
        except Exception:
            pass

    def _start_tts_worker(self) -> None:
        if self.tts_thread and self.tts_thread.is_alive():
            # If a previous worker is winding down after pause/stop, wait briefly.
            if self.tts_stop_event.is_set() and self.tts_thread != threading.current_thread():
                self.tts_thread.join(timeout=1.0)
            if self.tts_thread and self.tts_thread.is_alive():
                return

        self.tts_stop_event.clear()
        # Build highlight map before starting speech
        combined_text = " ".join(self.tts_sentences) if self.tts_sentences else ""
        self.tts_sentence_rects = self._build_sentence_highlight_map(combined_text)

        def _run_speech() -> None:
            local_engine = None
            try:
                local_engine = pyttsx3.init()
                local_engine.setProperty("rate", self.tts_rate)
                with self.tts_lock:
                    self.tts_engine = local_engine

                while self.tts_sentence_index < len(self.tts_sentences):
                    if self.tts_stop_event.is_set():
                        break

                    sentence = self.tts_sentences[self.tts_sentence_index]
                    local_engine.say(sentence)
                    
                    # Update highlight before speaking
                    self.root.after(0, self._draw_sentence_highlight)
                    local_engine.runAndWait()

                    if self.tts_stop_event.is_set():
                        break

                    self.tts_sentence_index += 1
                    # Update highlight for next sentence
                    self.root.after(0, self._draw_sentence_highlight)
            except Exception:
                pass
            finally:
                if local_engine is not None:
                    try:
                        local_engine.stop()
                    except Exception:
                        pass

                with self.tts_lock:
                    self.tts_engine = None

                finished_all = self.tts_sentence_index >= len(self.tts_sentences)
                if finished_all:
                    self.tts_sentences = []
                    self.tts_sentence_index = 0
                    self.tts_is_paused = False
                    self.tts_sentence_rects = []
                # Clear highlight when done
                self.root.after(0, lambda: self.canvas.delete(self.canvas_highlight_id) if self.canvas_highlight_id else None)
                self.root.after(0, self._sync_tts_buttons)

        self.tts_thread = threading.Thread(target=_run_speech, daemon=True)
        self.tts_thread.start()
        self._sync_tts_buttons()

    def _sync_tts_buttons(self) -> None:
        if not hasattr(self, "pause_button"):
            return

        self.pause_button.configure(text="Resume" if self.tts_is_paused else "Pause")

    def _speak_current_page(self) -> None:
        if not self.tts_enabled:
            messagebox.showwarning("TTS Unavailable", "Text-to-speech engine is not available on this system.")
            return

        text = self._get_current_page_text()
        if not text:
            messagebox.showinfo("No Text Found", "No readable text found on this page.")
            return

        self._stop_speaking(silent=True, reset_position=True)
        self.tts_sentences = self._split_text_for_tts(text)
        self.tts_sentence_index = 0
        self.tts_is_paused = False
        self._start_tts_worker()

    def _toggle_pause_tts(self) -> None:
        if not self.tts_enabled:
            return

        is_speaking = self.tts_thread is not None and self.tts_thread.is_alive()
        has_remaining = self.tts_sentence_index < len(self.tts_sentences)

        if is_speaking and not self.tts_is_paused:
            self.tts_is_paused = True
            self.tts_stop_event.set()
            with self.tts_lock:
                if self.tts_engine is not None:
                    try:
                        self.tts_engine.stop()
                    except Exception:
                        pass

            if self.tts_thread and self.tts_thread.is_alive() and self.tts_thread != threading.current_thread():
                self.tts_thread.join(timeout=1.0)

            self._sync_tts_buttons()
            return

        if self.tts_is_paused and has_remaining:
            if self.tts_thread and self.tts_thread.is_alive() and self.tts_thread != threading.current_thread():
                self.tts_thread.join(timeout=1.0)
            self.tts_is_paused = False
            self._start_tts_worker()
            return

    def _stop_speaking(self, silent: bool = False, reset_position: bool = True) -> None:
        if not self.tts_enabled:
            if not silent:
                messagebox.showwarning("TTS Unavailable", "Text-to-speech engine is not available on this system.")
            return

        self.tts_stop_event.set()

        with self.tts_lock:
            if self.tts_engine is not None:
                try:
                    self.tts_engine.stop()
                except Exception:
                    pass

        if self.tts_thread and self.tts_thread.is_alive() and self.tts_thread != threading.current_thread():
            self.tts_thread.join(timeout=2.0)

        self.tts_is_paused = False
        if reset_position:
            self.tts_sentences = []
            self.tts_sentence_index = 0
            self.tts_sentence_rects = []
        if self.canvas_highlight_id is not None:
            self.canvas.delete(self.canvas_highlight_id)
            self.canvas_highlight_id = None
        self._sync_tts_buttons()

    def _open_pdf_dialog(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Select PDF files",
            filetypes=[("PDF files", "*.pdf")],
        )
        if not paths:
            return

        selected_paths = [Path(path) for path in paths]
        self._add_pdfs(selected_paths)

    def _add_pdfs(self, paths: list[Path]) -> None:
        first_new_path = None
        for path in paths:
            if path.suffix.lower() != ".pdf" or not path.exists():
                continue

            if path not in self.library_paths:
                self.library_paths.append(path)
                first_new_path = first_new_path or path

            key = str(path)
            if key not in self.file_states:
                self.file_states[key] = {"page": 1, "zoom": 1.0}

        if not self.library_paths:
            return

        self._refresh_library_listbox()

        target = first_new_path or self.pdf_path or self.library_paths[0]
        self._switch_to_pdf(target)

    def _get_document(self, path: Path) -> pdfium.PdfDocument | None:
        key = str(path)
        if key in self.doc_cache:
            return self.doc_cache[key]

        try:
            document = pdfium.PdfDocument(str(path))
        except Exception as error:  # pragma: no cover - GUI error path
            messagebox.showerror("Open Failed", f"Could not open PDF.\n\n{error}")
            return None

        if len(document) == 0:
            messagebox.showwarning("Empty PDF", "The selected file does not contain pages.")
            return None

        self.doc_cache[key] = document
        return document

    def _get_fitz_document(self, path: Path) -> fitz.Document | None:
        key = str(path)
        if key in self.fitz_doc_cache:
            return self.fitz_doc_cache[key]

        try:
            document = fitz.open(str(path))
        except Exception as error:  # pragma: no cover - GUI error path
            messagebox.showerror("Open Failed", f"Could not parse PDF links.\n\n{error}")
            return None

        self.fitz_doc_cache[key] = document
        return document

    def _switch_to_pdf(self, path: Path) -> None:
        document = self._get_document(path)
        if document is None:
            return

        self._stop_speaking(silent=True)
        if self.canvas_highlight_id is not None:
            self.canvas.delete(self.canvas_highlight_id)
            self.canvas_highlight_id = None
        self._remember_active_state()

        self.pdf_doc = document
        self.pdf_path = path

        key = str(path)
        restore_state = self.file_states.get(key, {"page": 1, "zoom": 1.0})

        saved_page = int(restore_state.get("page", 1))
        saved_zoom = float(restore_state.get("zoom", 1.0))
        self.page_index = max(0, min(len(self.pdf_doc) - 1, saved_page - 1))

        if saved_zoom <= 0:
            self.zoom = self._calculate_fit_zoom(self.page_index)
        else:
            self.zoom = max(MIN_ZOOM, min(MAX_ZOOM, saved_zoom))

        self._set_controls_enabled(True)
        self._render_current_page()
        self._select_library_item(path)
        self._save_session()

    def _refresh_library_listbox(self) -> None:
        self.library_listbox.delete(0, tk.END)
        for path in self.library_paths:
            self.library_listbox.insert(tk.END, path.name)

    def _select_library_item(self, path: Path) -> None:
        try:
            index = self.library_paths.index(path)
        except ValueError:
            return

        self.library_listbox.selection_clear(0, tk.END)
        self.library_listbox.selection_set(index)
        self.library_listbox.activate(index)
        self.library_listbox.see(index)

    def _on_library_select(self, _: tk.Event) -> None:
        selected = self.library_listbox.curselection()
        if not selected:
            return

        selected_path = self.library_paths[selected[0]]
        if self.pdf_path == selected_path:
            return

        self._switch_to_pdf(selected_path)

    def _render_current_page(self) -> None:
        if not self.pdf_doc:
            return

        try:
            page = self.pdf_doc[self.page_index]
            bitmap = page.render(scale=self.zoom * RENDER_QUALITY)
            pil_image = bitmap.to_pil()
        except Exception as error:  # pragma: no cover - GUI error path
            messagebox.showerror("Render Failed", f"Could not render page.\n\n{error}")
            return

        self.photo_image = ImageTk.PhotoImage(pil_image)
        self.canvas.delete("all")
        self.canvas_image_id = self.canvas.create_image(0, 0, image=self.photo_image, anchor="nw")
        self.canvas_highlight_id = None
        self._update_canvas_layout()
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)

        self._build_page_link_regions()
        self.page_entry.delete(0, tk.END)
        self.page_entry.insert(0, str(self.page_index + 1))

        self._update_status()

    def _build_page_link_regions(self) -> None:
        self.page_link_regions = []
        if not self.pdf_path:
            return

        fitz_doc = self._get_fitz_document(self.pdf_path)
        if fitz_doc is None or self.page_index >= len(fitz_doc):
            return

        try:
            page = fitz_doc.load_page(self.page_index)
            links = page.get_links()
        except Exception:
            return

        for link in links:
            target_page = link.get("page")
            rect = link.get("from")
            if not isinstance(target_page, int) or target_page < 0:
                continue
            if rect is None:
                continue

            x0, y0, x1, y1 = float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1)
            self.page_link_regions.append(((x0, y0, x1, y1), target_page))

    def _update_status(self) -> None:
        if not self.pdf_doc or not self.pdf_path:
            self.status_var.set("No PDF loaded")
            return

        zoom_percent = int(round(self.zoom * 100))
        page_display = self.page_index + 1
        total_pages = len(self.pdf_doc)
        library_count = len(self.library_paths)
        self.status_var.set(
            f"{self.pdf_path.name}  |  Page {page_display}/{total_pages}  |  {zoom_percent}%  |  Library {library_count}"
        )

    def _remember_active_state(self) -> None:
        if not self.pdf_path:
            return

        self.file_states[str(self.pdf_path)] = {
            "page": self.page_index + 1,
            "zoom": self.zoom,
        }

    def _update_canvas_layout(self) -> None:
        if not self.photo_image or self.canvas_image_id is None:
            return

        canvas_width = max(1, self.canvas.winfo_width())
        canvas_height = max(1, self.canvas.winfo_height())
        image_width = self.photo_image.width()
        image_height = self.photo_image.height()

        region_width = max(canvas_width, image_width + (PAGE_PADDING * 2))
        region_height = max(canvas_height, image_height + (PAGE_PADDING * 2))

        x = (region_width - image_width) / 2
        y = PAGE_PADDING
        self.canvas.coords(self.canvas_image_id, x, y)
        self.canvas.configure(scrollregion=(0, 0, region_width, region_height))

    def _on_canvas_configure(self, _: tk.Event) -> None:
        self._update_canvas_layout()

    def _on_mousewheel(self, event: tk.Event) -> str | None:
        if not self.pdf_doc:
            return None

        if getattr(event, "num", None) == 4:
            scroll_units = -1
        elif getattr(event, "num", None) == 5:
            scroll_units = 1
        else:
            delta = int(getattr(event, "delta", 0))
            if delta == 0:
                return "break"
            scroll_units = -int(delta / 120)
            if scroll_units == 0:
                scroll_units = -1 if delta > 0 else 1

        top, bottom = self.canvas.yview()

        if scroll_units > 0 and bottom >= 0.999 and self.page_index < len(self.pdf_doc) - 1:
            self._go_next()
            self.canvas.yview_moveto(0)
            return "break"

        if scroll_units < 0 and top <= 0.001 and self.page_index > 0:
            self._go_previous()
            self.canvas.yview_moveto(1.0)
            return "break"

        self.canvas.yview_scroll(scroll_units, "units")
        return "break"

    def _on_canvas_click(self, event: tk.Event) -> str | None:
        if not self.pdf_doc or not self.pdf_path or self.canvas_image_id is None or not self.photo_image:
            return None

        image_coords = self.canvas.coords(self.canvas_image_id)
        if len(image_coords) < 2:
            return None

        image_x, image_y = image_coords[0], image_coords[1]
        canvas_x = self.canvas.canvasx(event.x)
        canvas_y = self.canvas.canvasy(event.y)

        image_px_x = canvas_x - image_x
        image_px_y = canvas_y - image_y

        image_width = self.photo_image.width()
        image_height = self.photo_image.height()
        if image_px_x < 0 or image_px_y < 0 or image_px_x > image_width or image_px_y > image_height:
            return None

        page = self.pdf_doc[self.page_index]
        page_width, page_height = page.get_size()
        if page_width <= 0 or page_height <= 0:
            return None

        point_x = (image_px_x / image_width) * page_width
        point_y = (image_px_y / image_height) * page_height

        for (x0, y0, x1, y1), target_page in self.page_link_regions:
            if x0 <= point_x <= x1 and y0 <= point_y <= y1:
                if 0 <= target_page < len(self.pdf_doc):
                    self.page_index = target_page
                    self._stop_speaking(silent=True)
                    self._remember_active_state()
                    self._render_current_page()
                    self._save_session()
                    return "break"

        return None

    def _on_page_down(self, _: tk.Event) -> str:
        if not self.pdf_doc:
            return "break"

        before_top, before_bottom = self.canvas.yview()
        if before_bottom >= 0.999 and self.page_index < len(self.pdf_doc) - 1:
            self._go_next()
            self.canvas.yview_moveto(0)
            return "break"

        self.canvas.yview_scroll(1, "pages")

        after_top, after_bottom = self.canvas.yview()
        if self.page_index < len(self.pdf_doc) - 1 and (
            (after_top, after_bottom) == (before_top, before_bottom) or after_bottom >= 0.999
        ):
            self._go_next()
            self.canvas.yview_moveto(0)

        return "break"

    def _on_page_up(self, _: tk.Event) -> str:
        if not self.pdf_doc:
            return "break"

        before_top, before_bottom = self.canvas.yview()
        if before_top <= 0.001 and self.page_index > 0:
            self._go_previous()
            self.canvas.yview_moveto(1.0)
            return "break"

        self.canvas.yview_scroll(-1, "pages")

        after_top, after_bottom = self.canvas.yview()
        if self.page_index > 0 and (
            (after_top, after_bottom) == (before_top, before_bottom) or after_top <= 0.001
        ):
            self._go_previous()
            self.canvas.yview_moveto(1.0)

        return "break"

    def _on_jump_enter(self, _: tk.Event) -> str:
        self._jump_to_page()
        return "break"

    def _jump_to_page(self) -> None:
        if not self.pdf_doc:
            return

        raw_value = self.page_entry.get().strip()
        if not raw_value:
            return

        try:
            requested_page = int(raw_value)
        except ValueError:
            messagebox.showwarning("Invalid Page", "Enter a valid page number.")
            return

        total_pages = len(self.pdf_doc)
        if requested_page < 1 or requested_page > total_pages:
            messagebox.showwarning("Invalid Page", f"Page must be between 1 and {total_pages}.")
            return

        self.page_index = requested_page - 1
        self._stop_speaking(silent=True)
        self._remember_active_state()
        self._render_current_page()
        self._save_session()

    def _go_previous(self) -> None:
        if not self.pdf_doc or self.page_index <= 0:
            return

        self.page_index -= 1
        self._stop_speaking(silent=True)
        self._remember_active_state()
        self._render_current_page()
        self._save_session()

    def _go_next(self) -> None:
        if not self.pdf_doc or self.page_index >= len(self.pdf_doc) - 1:
            return

        self.page_index += 1
        self._stop_speaking(silent=True)
        self._remember_active_state()
        self._render_current_page()
        self._save_session()

    def _adjust_zoom(self, delta: float) -> None:
        if not self.pdf_doc:
            return

        next_zoom = max(MIN_ZOOM, min(MAX_ZOOM, self.zoom + delta))
        if abs(next_zoom - self.zoom) < 1e-9:
            return

        self.zoom = round(next_zoom, 2)
        self._remember_active_state()
        self._render_current_page()
        self._save_session()

    def _calculate_fit_zoom(self, page_index: int) -> float:
        if not self.pdf_doc:
            return 1.0

        canvas_width = max(1, self.canvas.winfo_width()) - (PAGE_PADDING * 2)
        canvas_height = max(1, self.canvas.winfo_height()) - (PAGE_PADDING * 2)

        page = self.pdf_doc[page_index]
        page_width, page_height = page.get_size()

        if page_width <= 0 or page_height <= 0:
            return 1.0

        fit_width = canvas_width / (page_width * RENDER_QUALITY)
        fit_height = canvas_height / (page_height * RENDER_QUALITY)
        fit_zoom = min(fit_width, fit_height)

        return max(MIN_ZOOM, min(MAX_ZOOM, round(fit_zoom, 2)))

    def _fit_current_page(self) -> None:
        if not self.pdf_doc:
            return

        self.zoom = self._calculate_fit_zoom(self.page_index)
        self._remember_active_state()
        self._render_current_page()
        self._save_session()

    def _reset_view(self) -> None:
        if not self.pdf_doc:
            return

        self.page_index = 0
        self.zoom = self._calculate_fit_zoom(self.page_index)
        self._remember_active_state()
        self._render_current_page()
        self._save_session()

    def _restore_last_session(self) -> None:
        if not SESSION_FILE.exists():
            return

        try:
            state = json.loads(SESSION_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return

        raw_library = state.get("library")
        if isinstance(raw_library, list):
            restored_paths = [
                Path(path)
                for path in raw_library
                if isinstance(path, str) and Path(path).exists() and Path(path).suffix.lower() == ".pdf"
            ]
        else:
            restored_paths = []

        if not restored_paths:
            saved_path = state.get("pdf_path")
            if isinstance(saved_path, str):
                fallback_path = Path(saved_path)
                if fallback_path.exists() and fallback_path.suffix.lower() == ".pdf":
                    restored_paths = [fallback_path]

        if not restored_paths:
            return

        raw_states = state.get("file_states")
        if isinstance(raw_states, dict):
            self.file_states = {
                str(path): {
                    "page": int(file_state.get("page", 1)),
                    "zoom": float(file_state.get("zoom", 1.0)),
                }
                for path, file_state in raw_states.items()
                if isinstance(path, str) and isinstance(file_state, dict)
            }

        legacy_path = state.get("pdf_path")
        if isinstance(legacy_path, str) and legacy_path not in self.file_states:
            self.file_states[legacy_path] = {
                "page": int(state.get("page", 1)),
                "zoom": float(state.get("zoom", 1.0)),
            }

        self._add_pdfs(restored_paths)

        active_path = state.get("active_pdf_path")
        if isinstance(active_path, str):
            preferred = Path(active_path)
            if preferred in self.library_paths:
                self._switch_to_pdf(preferred)

    def _save_session(self) -> None:
        if not self.library_paths:
            return

        self._remember_active_state()

        state = {
            "library": [str(path) for path in self.library_paths],
            "active_pdf_path": str(self.pdf_path) if self.pdf_path else None,
            "file_states": self.file_states,
        }

        try:
            SESSION_FILE.write_text(json.dumps(state), encoding="utf-8")
        except OSError:
            # Ignore persistence failures to avoid blocking the reader UX.
            pass

    def _on_close(self) -> None:
        self._stop_speaking(silent=True)
        self._save_session()
        for document in self.fitz_doc_cache.values():
            try:
                document.close()
            except Exception:
                pass
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    PdfReaderApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
