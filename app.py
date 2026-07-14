import os
import io
import fitz
import threading
from PIL import Image, ImageEnhance, ImageChops
from pathlib import Path
from svglib.svglib import svg2rlg
from reportlab.graphics import renderPM
import customtkinter as ctk
from tkinter import filedialog
import subprocess
import platform
import cv2
import numpy as np
from PIL import ImageTk
import pytesseract
import re

ctk.set_appearance_mode("System")
ctk.set_default_color_theme("blue")

def parse_page_ranges(pages_str, total_pages):
    if not pages_str or pages_str.strip().lower() == "all":
        return list(range(total_pages))
    
    pages = set()
    parts = pages_str.split(',')
    for part in parts:
        part = part.strip()
        if '-' in part:
            try:
                start, end = part.split('-')
                start = max(1, int(start))
                end = min(total_pages, int(end))
                pages.update(range(start - 1, end))
            except ValueError:
                pass
        else:
            try:
                val = int(part)
                if 1 <= val <= total_pages:
                    pages.add(val - 1)
            except ValueError:
                pass
    return sorted(list(pages))

class PositionGrid(ctk.CTkFrame):
    def __init__(self, master, command=None, **kwargs):
        super().__init__(master, **kwargs)
        self.command = command
        self.selected_pos = "center"
        
        self.buttons = {}
        positions = [
            ("top-left", 0, 0), ("top-center", 0, 1), ("top-right", 0, 2),
            ("center-left", 1, 0), ("center", 1, 1), ("center-right", 1, 2),
            ("bottom-left", 2, 0), ("bottom-center", 2, 1), ("bottom-right", 2, 2)
        ]
        
        for name, r, c in positions:
            btn = ctk.CTkButton(self, text="", width=30, height=30, 
                                corner_radius=6, border_width=2,
                                fg_color="transparent" if name != self.selected_pos else ["#3B8ED0", "#1F6AA5"],
                                border_color=["#979DA2", "#565B5E"],
                                command=lambda n=name: self.select_pos(n))
            btn.grid(row=r, column=c, padx=2, pady=2)
            self.buttons[name] = btn

    def select_pos(self, name):
        self.selected_pos = name
        for btn_name, btn in self.buttons.items():
            if btn_name == name:
                btn.configure(fg_color=["#3B8ED0", "#1F6AA5"])
            else:
                btn.configure(fg_color="transparent")
        if self.command:
            self.command(name)
            
    def get(self):
        return self.selected_pos
        
    def set_disabled(self, disabled):
        state = "disabled" if disabled else "normal"
        for btn in self.buttons.values():
            btn.configure(state=state)

class EraserWindow(ctk.CTkToplevel):
    def __init__(self, master, img, callback):
        super().__init__(master)
        self.title("Select Area to Erase")
        self.callback = callback
        
        w, h = img.size
        max_w, max_h = 1000, 800
        self.scale = 1.0
        if w > max_w or h > max_h:
            self.scale = min(max_w / w, max_h / h)
            new_w, new_h = int(w * self.scale), int(h * self.scale)
            self.disp_img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
        else:
            self.disp_img = img.copy()

        self.geometry(f"{self.disp_img.width}x{self.disp_img.height+50}")
        
        self.tk_img = ImageTk.PhotoImage(self.disp_img)
        self.canvas = ctk.CTkCanvas(self, width=self.disp_img.width, height=self.disp_img.height, cursor="cross")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.create_image(0, 0, anchor="nw", image=self.tk_img)
        
        self.rect_id = None
        self.start_x = None
        self.start_y = None
        self.current_rect = None

        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)

        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.pack(fill="x", pady=5)
        
        ctk.CTkButton(btn_frame, text="Confirm", command=self.confirm).pack(side="left", padx=10)
        ctk.CTkButton(btn_frame, text="Clear", command=self.clear).pack(side="left", padx=10)
        
        self.grab_set()
        
    def on_press(self, event):
        self.start_x = event.x
        self.start_y = event.y
        if self.rect_id:
            self.canvas.delete(self.rect_id)
        self.rect_id = self.canvas.create_rectangle(self.start_x, self.start_y, self.start_x, self.start_y, outline="red", width=2)
        
    def on_drag(self, event):
        self.canvas.coords(self.rect_id, self.start_x, self.start_y, event.x, event.y)
        
    def on_release(self, event):
        end_x, end_y = event.x, event.y
        x1, x2 = min(self.start_x, end_x), max(self.start_x, end_x)
        y1, y2 = min(self.start_y, end_y), max(self.start_y, end_y)
        
        orig_x, orig_y = int(x1 / self.scale), int(y1 / self.scale)
        orig_w, orig_h = int((x2 - x1) / self.scale), int((y2 - y1) / self.scale)
        
        self.current_rect = (orig_x, orig_y, orig_w, orig_h)
        
    def clear(self):
        if self.rect_id:
            self.canvas.delete(self.rect_id)
        self.rect_id = None
        self.current_rect = None
        
    def confirm(self):
        self.callback(self.current_rect)
        self.destroy()

class PDFWatermarkApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("PDF to Image Watermark Pro")
        self.geometry("850x900")

        # Variables
        self.input_mode = ctk.StringVar(value="file")
        self.input_path = ctk.StringVar()
        self.wm_path = ctk.StringVar()
        self.output_dir = ctk.StringVar(value=os.path.join(os.getcwd(), "processed_outputs"))
        self.page_range = ctk.StringVar(value="all")
        
        self.out_format = ctk.StringVar(value="WebP")
        self.target_kb = ctk.StringVar(value="100")
        
        self.out_width = ctk.StringVar(value="1920")
        self.out_height = ctk.StringVar(value="1080")
        self.keep_aspect = ctk.BooleanVar(value=True)

        self.size_val = ctk.IntVar(value=40)
        self.inset_val = ctk.IntVar(value=50)
        self.opacity_val = ctk.IntVar(value=100)
        self.rotation_val = ctk.IntVar(value=0)
        self.repeat_wm = ctk.BooleanVar(value=False)
        self.erase_rect = None
        self.extract_title = ctk.BooleanVar(value=False)
        self.create_subfolders = ctk.BooleanVar(value=True)

        self.setup_ui()

    def setup_ui(self):
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self.scroll_frame = ctk.CTkScrollableFrame(self)
        self.scroll_frame.grid(row=0, column=0, padx=10, pady=10, sticky="nsew")
        self.scroll_frame.grid_columnconfigure(1, weight=1)

        # 1. Input/Output Settings
        sec1 = ctk.CTkLabel(self.scroll_frame, text="1. Input & Output Files", font=ctk.CTkFont(weight="bold", size=16))
        sec1.grid(row=0, column=0, columnspan=3, padx=10, pady=(10, 10), sticky="w")

        # Mode
        mode_frame = ctk.CTkFrame(self.scroll_frame, fg_color="transparent")
        mode_frame.grid(row=1, column=1, columnspan=2, sticky="w", padx=10)
        ctk.CTkRadioButton(mode_frame, text="Single File", variable=self.input_mode, value="file", command=self.on_mode_change).pack(side="left", padx=(0, 20))
        ctk.CTkRadioButton(mode_frame, text="Entire Folder (Batch)", variable=self.input_mode, value="folder", command=self.on_mode_change).pack(side="left")
        
        self.subfolder_chk = ctk.CTkCheckBox(mode_frame, text="Subfolders per PDF", variable=self.create_subfolders)
        self.subfolder_chk.pack(side="left", padx=(20, 0))

        # Input Path
        self.in_label = ctk.CTkLabel(self.scroll_frame, text="Input PDF:")
        self.in_label.grid(row=2, column=0, padx=10, pady=10, sticky="e")
        self.in_entry = ctk.CTkEntry(self.scroll_frame, textvariable=self.input_path)
        self.in_entry.grid(row=2, column=1, padx=10, pady=10, sticky="we")
        self.in_btn = ctk.CTkButton(self.scroll_frame, text="Browse", command=self.select_input)
        self.in_btn.grid(row=2, column=2, padx=10, pady=10)

        # WM Path
        self.wm_label = ctk.CTkLabel(self.scroll_frame, text="Watermark (SVG/PNG):")
        self.wm_label.grid(row=3, column=0, padx=10, pady=10, sticky="e")
        self.wm_entry = ctk.CTkEntry(self.scroll_frame, textvariable=self.wm_path)
        self.wm_entry.grid(row=3, column=1, padx=10, pady=10, sticky="we")
        self.wm_btn = ctk.CTkButton(self.scroll_frame, text="Browse", command=self.select_wm)
        self.wm_btn.grid(row=3, column=2, padx=10, pady=10)

        # Out Path
        self.out_label = ctk.CTkLabel(self.scroll_frame, text="Output Folder:")
        self.out_label.grid(row=4, column=0, padx=10, pady=10, sticky="e")
        self.out_entry = ctk.CTkEntry(self.scroll_frame, textvariable=self.output_dir)
        self.out_entry.grid(row=4, column=1, padx=10, pady=10, sticky="we")
        self.out_btn = ctk.CTkButton(self.scroll_frame, text="Browse", command=self.select_out_dir)
        self.out_btn.grid(row=4, column=2, padx=10, pady=10)
        
        # Pages & Eraser
        ctk.CTkLabel(self.scroll_frame, text="Pages (e.g. 1-3, 5):").grid(row=5, column=0, padx=10, pady=10, sticky="e")
        
        page_frame = ctk.CTkFrame(self.scroll_frame, fg_color="transparent")
        page_frame.grid(row=5, column=1, columnspan=2, sticky="we", padx=10, pady=10)
        
        ctk.CTkEntry(page_frame, textvariable=self.page_range, placeholder_text="all", width=100).pack(side="left")
        
        self.erase_btn = ctk.CTkButton(page_frame, text="Magic Eraser", command=self.open_eraser, width=120)
        self.erase_btn.pack(side="left", padx=(20, 10))
        
        self.erase_lbl = ctk.CTkLabel(page_frame, text="Not Set", text_color="gray")
        self.erase_lbl.pack(side="left")


        # 2. Format & Size Settings
        sec2 = ctk.CTkLabel(self.scroll_frame, text="2. Image Settings", font=ctk.CTkFont(weight="bold", size=16))
        sec2.grid(row=6, column=0, columnspan=3, padx=10, pady=(20, 10), sticky="w")

        fmt_frame = ctk.CTkFrame(self.scroll_frame, fg_color="transparent")
        fmt_frame.grid(row=7, column=1, columnspan=2, sticky="w", padx=10)
        ctk.CTkLabel(fmt_frame, text="Format:").pack(side="left", padx=(0,5))
        ctk.CTkOptionMenu(fmt_frame, values=["WebP", "JPEG", "PNG"], variable=self.out_format).pack(side="left", padx=(0,20))
        
        self.extract_title_chk = ctk.CTkCheckBox(fmt_frame, text="Extract Title for Filename", variable=self.extract_title)
        self.extract_title_chk.pack(side="left", padx=10)
        
        ctk.CTkLabel(fmt_frame, text="Target Size (KB):").pack(side="left", padx=(10,5))
        ctk.CTkEntry(fmt_frame, textvariable=self.target_kb, width=60).pack(side="left")
        
        size_frame = ctk.CTkFrame(self.scroll_frame, fg_color="transparent")
        size_frame.grid(row=8, column=1, columnspan=2, sticky="w", padx=10, pady=5)
        ctk.CTkLabel(size_frame, text="Width:").pack(side="left", padx=(0,5))
        ctk.CTkEntry(size_frame, textvariable=self.out_width, width=70).pack(side="left", padx=(0,15))
        ctk.CTkLabel(size_frame, text="Height:").pack(side="left", padx=(0,5))
        self.height_entry = ctk.CTkEntry(size_frame, textvariable=self.out_height, width=70)
        self.height_entry.pack(side="left", padx=(0,15))
        self.aspect_cb = ctk.CTkCheckBox(size_frame, text="Keep Aspect Ratio", variable=self.keep_aspect, command=self.toggle_aspect)
        self.aspect_cb.pack(side="left")
        self.toggle_aspect()


        # 3. Watermark Settings
        sec3 = ctk.CTkLabel(self.scroll_frame, text="3. Watermark Appearance", font=ctk.CTkFont(weight="bold", size=16))
        sec3.grid(row=9, column=0, columnspan=3, padx=10, pady=(20, 10), sticky="w")
        
        # Size
        ctk.CTkLabel(self.scroll_frame, text="Size (%)").grid(row=10, column=0, padx=10, pady=5, sticky="e")
        sz_sl = ctk.CTkSlider(self.scroll_frame, from_=5, to=100, number_of_steps=95, command=lambda v: self.update_lbl(self.sz_lbl, v, "%"))
        sz_sl.set(self.size_val.get())
        sz_sl.grid(row=10, column=1, padx=10, pady=5, sticky="we")
        sz_sl.configure(variable=self.size_val)
        self.sz_lbl = ctk.CTkLabel(self.scroll_frame, text=f"{self.size_val.get()}%")
        self.sz_lbl.grid(row=10, column=2, padx=10, pady=5, sticky="w")

        # Inset
        ctk.CTkLabel(self.scroll_frame, text="Inset (px)").grid(row=11, column=0, padx=10, pady=5, sticky="e")
        ins_sl = ctk.CTkSlider(self.scroll_frame, from_=0, to=300, number_of_steps=300, command=lambda v: self.update_lbl(self.ins_lbl, v, ""))
        ins_sl.set(self.inset_val.get())
        ins_sl.grid(row=11, column=1, padx=10, pady=5, sticky="we")
        ins_sl.configure(variable=self.inset_val)
        self.ins_lbl = ctk.CTkLabel(self.scroll_frame, text=f"{self.inset_val.get()}")
        self.ins_lbl.grid(row=11, column=2, padx=10, pady=5, sticky="w")

        # Opacity
        ctk.CTkLabel(self.scroll_frame, text="Opacity (%)").grid(row=12, column=0, padx=10, pady=5, sticky="e")
        op_sl = ctk.CTkSlider(self.scroll_frame, from_=5, to=100, number_of_steps=95, command=lambda v: self.update_lbl(self.op_lbl, v, "%"))
        op_sl.set(self.opacity_val.get())
        op_sl.grid(row=12, column=1, padx=10, pady=5, sticky="we")
        op_sl.configure(variable=self.opacity_val)
        self.op_lbl = ctk.CTkLabel(self.scroll_frame, text=f"{self.opacity_val.get()}%")
        self.op_lbl.grid(row=12, column=2, padx=10, pady=5, sticky="w")
        
        # Rotation
        ctk.CTkLabel(self.scroll_frame, text="Rotation (°)").grid(row=13, column=0, padx=10, pady=5, sticky="e")
        rot_sl = ctk.CTkSlider(self.scroll_frame, from_=-180, to=180, number_of_steps=360, command=lambda v: self.update_lbl(self.rot_lbl, v, "°"))
        rot_sl.set(self.rotation_val.get())
        rot_sl.grid(row=13, column=1, padx=10, pady=5, sticky="we")
        rot_sl.configure(variable=self.rotation_val)
        self.rot_lbl = ctk.CTkLabel(self.scroll_frame, text=f"{self.rotation_val.get()}°")
        self.rot_lbl.grid(row=13, column=2, padx=10, pady=5, sticky="w")

        # Position & Repeat
        pos_frame = ctk.CTkFrame(self.scroll_frame, fg_color="transparent")
        pos_frame.grid(row=14, column=1, columnspan=2, sticky="w", padx=10, pady=10)
        
        self.pos_grid = PositionGrid(pos_frame)
        self.pos_grid.pack(side="left", padx=(0, 20))
        
        ctk.CTkCheckBox(pos_frame, text="Repeat Watermark (Tiling)", variable=self.repeat_wm, command=self.toggle_repeat).pack(side="left")

        # Actions
        act_frame = ctk.CTkFrame(self.scroll_frame, fg_color="transparent")
        act_frame.grid(row=15, column=0, columnspan=3, pady=30)
        
        self.preview_btn = ctk.CTkButton(act_frame, text="Preview First Page", fg_color="transparent", border_width=2, text_color=("gray10", "#DCE4EE"), command=self.preview)
        self.preview_btn.pack(side="left", padx=10)
        
        self.process_btn = ctk.CTkButton(act_frame, text="Process PDF", command=self.start_processing)
        self.process_btn.pack(side="left", padx=10)

        # Status & Progress
        self.status_label = ctk.CTkLabel(self.scroll_frame, text="Ready", text_color="gray")
        self.status_label.grid(row=16, column=0, columnspan=3, padx=10, pady=(0, 10))
        
        self.progress_bar = ctk.CTkProgressBar(self.scroll_frame, mode="determinate")
        self.progress_bar.grid(row=17, column=0, columnspan=3, padx=20, pady=(0, 20), sticky="we")
        self.progress_bar.grid(row=17, column=0, columnspan=3, padx=20, pady=(0, 20), sticky="we")
        self.progress_bar.set(0)

    def open_eraser(self):
        s = self.get_settings()
        if not s or not os.path.exists(s['input']):
            self.status_label.configure(text="Error: Please select a valid input PDF first.", text_color="red")
            return
            
        target_pdf = s['input']
        if s['mode'] == 'folder':
            pdfs = [os.path.join(s['input'], f) for f in os.listdir(s['input']) if f.lower().endswith(".pdf")]
            if not pdfs:
                self.status_label.configure(text="Error: No PDFs found in folder.", text_color="red")
                return
            target_pdf = pdfs[0]
            
        doc = fitz.open(target_pdf)
        page = doc.load_page(0)
        mat = fitz.Matrix(2.0, 2.0)
        pix = page.get_pixmap(matrix=mat)
        img = Image.open(io.BytesIO(pix.tobytes("jpg"))).convert("RGB")
        doc.close()
        
        EraserWindow(self, img, self.set_eraser_rect)
        
    def set_eraser_rect(self, rect):
        self.erase_rect = rect
        if rect:
            self.erase_lbl.configure(text=f"Set: {rect[2]}x{rect[3]}", text_color="green")
        else:
            self.erase_lbl.configure(text="Not Set", text_color="gray")

    def on_mode_change(self):
        mode = self.input_mode.get()
        if mode == "file":
            self.in_label.configure(text="Input PDF:")
        else:
            self.in_label.configure(text="Input Folder:")
            
    def toggle_aspect(self):
        if self.keep_aspect.get():
            self.height_entry.configure(state="disabled", fg_color=["#EBEBEB", "#2B2B2B"])
        else:
            self.height_entry.configure(state="normal", fg_color=["#F9F9FA", "#343638"])
            
    def toggle_repeat(self):
        self.pos_grid.set_disabled(self.repeat_wm.get())

    def update_lbl(self, lbl, val, suffix):
        lbl.configure(text=f"{int(val)}{suffix}")

    def select_input(self):
        if self.input_mode.get() == "file":
            path = filedialog.askopenfilename(filetypes=[("PDF files", "*.pdf")])
        else:
            path = filedialog.askdirectory()
        if path:
            self.input_path.set(path)

    def select_wm(self):
        path = filedialog.askopenfilename(filetypes=[("Image files", "*.svg *.png")])
        if path:
            self.wm_path.set(path)

    def select_out_dir(self):
        path = filedialog.askdirectory()
        if path:
            self.output_dir.set(path)

    def get_settings(self):
        try:
            out_w = int(self.out_width.get())
            out_h = int(self.out_height.get()) if not self.keep_aspect.get() else None
            kb = float(self.target_kb.get()) if self.target_kb.get() else 100.0
        except ValueError:
            return None
            
        return {
            "mode": self.input_mode.get(),
            "input": self.input_path.get(),
            "wm": self.wm_path.get(),
            "out_dir": self.output_dir.get(),
            "pages": self.page_range.get(),
            "fmt": self.out_format.get(),
            "target_kb": kb,
            "out_w": out_w,
            "out_h": out_h,
            "keep_aspect": self.keep_aspect.get(),
            "size": self.size_val.get(),
            "inset": self.inset_val.get(),
            "opacity": self.opacity_val.get(),
            "rotation": self.rotation_val.get(),
            "repeat": self.repeat_wm.get(),
            "position": self.pos_grid.get(),
            "extract_title": self.extract_title.get(),
            "subfolders": self.create_subfolders.get()
        }

    def preview(self):
        s = self.get_settings()
        if not s:
            self.status_label.configure(text="Error: Invalid numerical values.", text_color="red")
            return
            
        if not os.path.exists(s['input']) or not os.path.exists(s['wm']):
            self.status_label.configure(text="Error: Valid Input & WM files required.", text_color="red")
            return
            
        target_pdf = s['input']
        if s['mode'] == 'folder':
            pdfs = [os.path.join(s['input'], f) for f in os.listdir(s['input']) if f.lower().endswith(".pdf")]
            if not pdfs:
                self.status_label.configure(text="Error: No PDFs found in folder.", text_color="red")
                return
            target_pdf = pdfs[0]

        self.preview_btn.configure(state="disabled")
        self.process_btn.configure(state="disabled")
        self.status_label.configure(text="Generating Preview...", text_color="black")
        
        thread = threading.Thread(target=self._run_preview, args=(s, target_pdf))
        thread.start()

    def _run_preview(self, s, pdf_path):
        temp_wm = "temp_wm.png"
        preview_out = "preview_temp.png"
        try:
            img = self._create_watermarked_image(pdf_path, 0, s, temp_wm)
            img.save(preview_out, "PNG")
            
            # Open the image with the default system viewer
            if platform.system() == 'Darwin':       # macOS
                subprocess.call(('open', preview_out))
            elif platform.system() == 'Windows':    # Windows
                os.startfile(preview_out)
            else:                                   # linux variants
                subprocess.call(('xdg-open', preview_out))
                
            self.update_status("Preview generated.", "green")
        except Exception as e:
            self.update_status(f"Preview Error: {str(e)}", "red")
        finally:
            self.after(0, lambda: self.preview_btn.configure(state="normal"))
            self.after(0, lambda: self.process_btn.configure(state="normal"))

    def start_processing(self):
        s = self.get_settings()
        if not s:
            self.status_label.configure(text="Error: Invalid numerical values.", text_color="red")
            return
            
        if not os.path.exists(s['input']) or not os.path.exists(s['wm']):
            self.status_label.configure(text="Error: Valid Input & WM required.", text_color="red")
            return

        self.preview_btn.configure(state="disabled")
        self.process_btn.configure(state="disabled")
        self.status_label.configure(text="Processing...", text_color="black")
        self.progress_bar.set(0)
        
        thread = threading.Thread(target=self._run_process, args=(s,))
        thread.start()

    def _create_watermarked_image(self, pdf_path, page_num, s, temp_wm_path):
        # 1. Load WM
        if s['wm'].lower().endswith(".svg"):
            if not os.path.exists(temp_wm_path):
                drawing = svg2rlg(s['wm'])
                renderPM.drawToFile(drawing, temp_wm_path, bbox=(0, 0, 1000, 1000))
            wm_img = Image.open(temp_wm_path).convert("RGBA")
        else:
            wm_img = Image.open(s['wm']).convert("RGBA")

        # Opacity
        if s['opacity'] < 100:
            alpha = wm_img.split()[3]
            alpha = ImageEnhance.Brightness(alpha).enhance(s['opacity'] / 100.0)
            wm_img.putalpha(alpha)
            
        # Rotation
        if s['rotation'] != 0:
            # Expand=True so it doesn't clip
            wm_img = wm_img.rotate(s['rotation'], expand=True, resample=Image.Resampling.BICUBIC)

        # 2. Load PDF Page
        doc = fitz.open(pdf_path)
        page = doc.load_page(page_num)
        zoom = 2.0
        mat = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=mat)
        img = Image.open(io.BytesIO(pix.tobytes("jpg"))).convert("RGB")
        doc.close()

        # Apply Eraser
        if self.erase_rect:
            ex, ey, ew, eh = self.erase_rect
            if ew > 0 and eh > 0:
                cv_img = np.array(img)
                cv_img = cv_img[:, :, ::-1].copy() # RGB to BGR
                
                mask = np.zeros(cv_img.shape[:2], dtype=np.uint8)
                mask[ey:ey+eh, ex:ex+ew] = 255
                
                inpainted = cv2.inpaint(cv_img, mask, 5, cv2.INPAINT_TELEA)
                inpainted = inpainted[:, :, ::-1] # BGR to RGB
                img = Image.fromarray(inpainted)
        
        img = img.convert("RGBA")

        # 3. Resize base image
        orig_w, orig_h = img.size
        if s['keep_aspect']:
            w_percent = (s['out_w'] / float(orig_w)) if orig_w > 0 else 1.0
            final_h = int(float(orig_h) * w_percent)
            final_w = s['out_w']
        else:
            final_w = s['out_w']
            final_h = s['out_h']
            
        img = img.resize((final_w, final_h), Image.Resampling.LANCZOS)
        img_w, img_h = img.size

        # 4. Scale watermark
        wm_scale = (int(img_w * (s['size'] / 100.0))) / wm_img.size[0]
        new_wm_size = (int(wm_img.size[0] * wm_scale), int(wm_img.size[1] * wm_scale))
        if new_wm_size[0] > 0 and new_wm_size[1] > 0:
            wm_img = wm_img.resize(new_wm_size, Image.Resampling.LANCZOS)
            wm_w, wm_h = wm_img.size
            
            overlay = Image.new("RGBA", img.size, (255, 255, 255, 0))

            if s['repeat']:
                # Tiling
                spacing_x = int(wm_w * 0.5)
                spacing_y = int(wm_h * 0.5)
                
                # We start negative so rotation doesn't leave blank corners
                for y in range(-wm_h, img_h + wm_h, wm_h + spacing_y):
                    for x in range(-wm_w, img_w + wm_w, wm_w + spacing_x):
                        # offset every other row for brick-like tiling
                        offset = (wm_w // 2) if (y // (wm_h + spacing_y)) % 2 != 0 else 0
                        overlay.paste(wm_img, (x + offset, y), wm_img)
            else:
                # Single Position
                paste_x, paste_y = 0, 0
                
                if "left" in s['position']:
                    paste_x = s['inset']
                elif "right" in s['position']:
                    paste_x = img_w - wm_w - s['inset']
                else: 
                    paste_x = (img_w - wm_w) // 2
                    
                if "top" in s['position']:
                    paste_y = s['inset']
                elif "bottom" in s['position']:
                    paste_y = img_h - wm_h - s['inset']
                else:
                    paste_y = (img_h - wm_h) // 2

                paste_x = max(0, min(paste_x, img_w - wm_w))
                paste_y = max(0, min(paste_y, img_h - wm_h))
                overlay.paste(wm_img, (paste_x, paste_y), wm_img)

            img = Image.alpha_composite(img, overlay)

        return img.convert("RGB") # Convert back to RGB for saving

    def _run_process(self, s):
        out_dir = Path(s['out_dir'])
        os.makedirs(out_dir, exist_ok=True)
        temp_wm = "temp_wm.png"
        
        try:
            pdfs = []
            if s['mode'] == 'file':
                pdfs = [s['input']]
            else:
                pdfs = [os.path.join(s['input'], f) for f in os.listdir(s['input']) if f.lower().endswith(".pdf")]
                
            total_pdfs = len(pdfs)
            if total_pdfs == 0:
                self.update_status("Error: No PDFs found.", "red")
                return
                
            processed_count = 0
            
            for pdf_idx, pdf_path in enumerate(pdfs):
                doc = fitz.open(pdf_path)
                total_pages = len(doc)
                pages_to_process = parse_page_ranges(s['pages'], total_pages)
                doc.close()
                
                pdf_name = Path(pdf_path).stem
                
                current_out_dir = out_dir
                if s['mode'] == 'folder' and s.get('subfolders', False):
                    current_out_dir = out_dir / pdf_name
                    os.makedirs(current_out_dir, exist_ok=True)
                
                for i, page_num in enumerate(pages_to_process):
                    self.update_status(f"Processing '{pdf_name}' - Page {page_num+1} ({i+1}/{len(pages_to_process)})")
                    
                    img = self._create_watermarked_image(pdf_path, page_num, s, temp_wm)
                    
                    # Save Logic
                    ext = s['fmt'].lower()
                    if ext == "jpeg": ext = "jpg"
                    
                    filename = f"p{page_num + 1}_{pdf_name}.{ext}"
                    if s['extract_title']:
                        title = self._extract_title_from_page(pdf_path, page_num)
                        if title:
                            if len(pages_to_process) > 1:
                                filename = f"p{page_num + 1}_{title}.{ext}"
                            else:
                                filename = f"{title}.{ext}"

                    out_file = current_out_dir / filename
                    
                    if s['fmt'] == "PNG":
                        img.save(out_file, "PNG")
                    else:
                        quality = 95
                        format_val = "JPEG" if s['fmt'] == "JPEG" else "WEBP"
                        
                        while quality > 10:
                            img.save(out_file, format_val, quality=quality)
                            if os.path.getsize(out_file) < s['target_kb'] * 1024:
                                break
                            quality -= 10
                            
                    processed_count += 1
                    
                    # update progress overall (approximation if batch)
                    if s['mode'] == 'file':
                        self.after(0, self.progress_bar.set, (i+1)/len(pages_to_process))
                    else:
                        overall_prog = (pdf_idx / total_pdfs) + ((i+1)/len(pages_to_process) * (1/total_pdfs))
                        self.after(0, self.progress_bar.set, overall_prog)

            self.update_status(f"Done! {processed_count} images saved to: {out_dir.name}", "green")
            
        except Exception as e:
            self.update_status(f"Error: {str(e)}", "red")
        finally:
            if os.path.exists(temp_wm):
                try: os.remove(temp_wm)
                except: pass
            self.after(0, lambda: self.preview_btn.configure(state="normal"))
            self.after(0, lambda: self.process_btn.configure(state="normal"))

    def update_status(self, text, color="black"):
        self.status_label.configure(text=text, text_color=color)

    def _extract_title_from_page(self, pdf_path, page_num):
        doc = fitz.open(pdf_path)
        page = doc.load_page(page_num)
        
        def clean_filename(name):
            try:
                from unidecode import unidecode
                name = unidecode(name)
            except ImportError:
                pass
                
            # Remove any character that is not alphanumeric, space, or hyphen
            name = re.sub(r'[^\w\s-]', '', name)
            
            # Condense multiple spaces into one
            name = re.sub(r'\s+', ' ', name).strip()
            
            if len(name) > 50:
                name = name[:50].strip()
            return name

        # 1. Try PyMuPDF embedded text
        text_dict = page.get_text("dict")
        max_size = -1
        best_text = ""
        if "blocks" in text_dict:
            for block in text_dict["blocks"]:
                if "lines" in block:
                    for line in block["lines"]:
                        for span in line["spans"]:
                            text = span["text"].strip()
                            if len(text) > 2:
                                size = span["size"]
                                if size > max_size:
                                    max_size = size
                                    best_text = text
        
        if best_text:
            doc.close()
            return clean_filename(best_text)
            
        # 2. OCR Fallback using PyTesseract
        mat = fitz.Matrix(2.0, 2.0)
        pix = page.get_pixmap(matrix=mat)
        img = Image.open(io.BytesIO(pix.tobytes("jpg"))).convert("RGB")
        doc.close()
        
        try:
            data = pytesseract.image_to_data(img, lang="bul+eng", output_type=pytesseract.Output.DICT)
            max_height = -1
            best_ocr_text = ""
            
            n_boxes = len(data['text'])
            line_heights = {}
            line_texts = {}
            for i in range(n_boxes):
                text = data['text'][i].strip()
                if len(text) < 2: continue
                
                line_id = f"{data['block_num'][i]}_{data['par_num'][i]}_{data['line_num'][i]}"
                h = data['height'][i]
                
                if line_id not in line_heights:
                    line_heights[line_id] = []
                    line_texts[line_id] = []
                    
                line_heights[line_id].append(h)
                line_texts[line_id].append(text)
                
            for line_id in line_heights:
                avg_h = sum(line_heights[line_id]) / len(line_heights[line_id])
                if avg_h > max_height:
                    max_height = avg_h
                    best_ocr_text = " ".join(line_texts[line_id])
                    
            if best_ocr_text:
                return clean_filename(best_ocr_text)
                
        except Exception as e:
            print(f"OCR Error: {e}")
            
        return ""

if __name__ == "__main__":
    app = PDFWatermarkApp()
    app.mainloop()
