import os
import io
import threading
from PIL import Image, ImageEnhance, ImageChops
from pathlib import Path
import customtkinter as ctk
from tkinter import filedialog
import subprocess
import platform
from PIL import ImageTk
import re

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

BG_COLOR = ("#F0F2F5", "#141619")
PANEL_COLOR = ("#FFFFFF", "#1F2228")
ACCENT_COLOR = ("#AF2324", "#AF2324")
HOVER_COLOR = ("#8A1B1D", "#8A1B1D")
FIELD_BG = ("#E2E4E7", "#141619")
TEXT_COLOR = ("#141619", "#DCE4EE")
MUTED_TEXT = ("#5C6470", "#9BA1A6")
BORDER_COLOR = ("#C0C4CC", "#565B5E")
CARD_BORDER = ("#E2E4E7", "#2A2D34")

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
        super().__init__(master, fg_color="transparent", **kwargs)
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
                                fg_color="transparent" if name != self.selected_pos else ACCENT_COLOR,
                                border_color="#565B5E",
                                hover_color=HOVER_COLOR,
                                command=lambda n=name: self.select_pos(n))
            btn.grid(row=r, column=c, padx=2, pady=2)
            self.buttons[name] = btn

    def select_pos(self, name):
        self.selected_pos = name
        for btn_name, btn in self.buttons.items():
            if btn_name == name:
                btn.configure(fg_color=ACCENT_COLOR, border_color=ACCENT_COLOR)
            else:
                btn.configure(fg_color="transparent", border_color="#565B5E")
        if self.command:
            self.command(name)
            
    def get(self):
        return self.selected_pos
        
    def set_disabled(self, disabled):
        state = "disabled" if disabled else "normal"
        for btn in self.buttons.values():
            btn.configure(state=state)

class EraserPanel(ctk.CTkFrame):
    def __init__(self, master, img, on_confirm, on_cancel):
        super().__init__(master, fg_color=PANEL_COLOR, corner_radius=15)
        self.on_confirm = on_confirm
        self.on_cancel = on_cancel
        self.orig_img = img
        
        # Heading
        ctk.CTkLabel(self, text="Magic Eraser", font=ctk.CTkFont(weight="bold", size=18), text_color=ACCENT_COLOR).pack(pady=(15, 5))
        ctk.CTkLabel(self, text="Draw to select area. Scroll to zoom. Right-click drag to pan.", font=ctk.CTkFont(size=12), text_color=TEXT_COLOR).pack(pady=(0, 10))

        canvas_container = ctk.CTkFrame(self, fg_color=BG_COLOR, corner_radius=10, border_width=1, border_color=BORDER_COLOR)
        canvas_container.pack(fill="both", expand=True, padx=15, pady=5)
        
        self.canvas = ctk.CTkCanvas(canvas_container, cursor="cross", bg="#141619", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, pady=10, padx=10)
        
        w, h = img.size
        max_w, max_h = 750, 750
        self.scale = 1.0
        if w > max_w or h > max_h:
            self.scale = min(max_w / w, max_h / h)
            
        self.rect_id = None
        self.start_x = None
        self.start_y = None
        self.current_rect = None

        self.img_id = self.canvas.create_image(0, 0, anchor="nw")
        
        self._update_image()
        
        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        
        self.canvas.bind("<ButtonPress-2>", self.on_pan_start)
        self.canvas.bind("<B2-Motion>", self.on_pan_drag)
        self.canvas.bind("<ButtonPress-3>", self.on_pan_start)
        self.canvas.bind("<B3-Motion>", self.on_pan_drag)
        
        self.canvas.bind("<MouseWheel>", self.on_zoom)
        self.canvas.bind("<Button-4>", self.on_zoom)
        self.canvas.bind("<Button-5>", self.on_zoom)

        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.pack(fill="x", pady=15, side="bottom")
        
        ctk.CTkButton(btn_frame, text="Confirm Selection", fg_color=ACCENT_COLOR, hover_color=HOVER_COLOR, command=self.confirm).pack(side="left", padx=10, expand=True)
        ctk.CTkButton(btn_frame, text="Clear", command=self.clear, fg_color=FIELD_BG, text_color=TEXT_COLOR, hover_color=("#E2E4E7", "#2A2D34")).pack(side="left", padx=10, expand=True)
        ctk.CTkButton(btn_frame, text="Cancel", command=self.on_cancel, fg_color=FIELD_BG, text_color=TEXT_COLOR, hover_color=("#E2E4E7", "#2A2D34")).pack(side="left", padx=10, expand=True)

    def _update_image(self):
        w, h = self.orig_img.size
        new_w, new_h = max(1, int(w * self.scale)), max(1, int(h * self.scale))
        self.disp_img = self.orig_img.resize((new_w, new_h), Image.Resampling.LANCZOS)
        self.tk_img = ImageTk.PhotoImage(self.disp_img)
        self.canvas.itemconfig(self.img_id, image=self.tk_img)
        self.canvas.configure(scrollregion=(0, 0, new_w, new_h))
        self._redraw_rect()
        
    def _redraw_rect(self):
        if self.current_rect:
            x, y, rw, rh = self.current_rect
            if self.rect_id:
                self.canvas.delete(self.rect_id)
            sx, sy = x * self.scale, y * self.scale
            sw, sh = rw * self.scale, rh * self.scale
            self.rect_id = self.canvas.create_rectangle(sx, sy, sx+sw, sy+sh, outline="red", width=2)
            
    def on_zoom(self, event):
        if event.num == 4 or getattr(event, 'delta', 0) > 0:
            self.scale *= 1.1
        elif event.num == 5 or getattr(event, 'delta', 0) < 0:
            self.scale /= 1.1
        self.scale = max(0.1, min(self.scale, 5.0))
        self._update_image()

    def on_pan_start(self, event):
        self.canvas.scan_mark(event.x, event.y)
        
    def on_pan_drag(self, event):
        self.canvas.scan_dragto(event.x, event.y, gain=1)

    def on_press(self, event):
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        self.start_x = cx
        self.start_y = cy
        
        if self.rect_id:
            self.canvas.delete(self.rect_id)
        self.rect_id = self.canvas.create_rectangle(self.start_x, self.start_y, self.start_x, self.start_y, outline="red", width=2)
        self.current_rect = None
        
    def on_drag(self, event):
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        self.canvas.coords(self.rect_id, self.start_x, self.start_y, cx, cy)
        
    def on_release(self, event):
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        x1, x2 = min(self.start_x, cx), max(self.start_x, cx)
        y1, y2 = min(self.start_y, cy), max(self.start_y, cy)
        orig_x, orig_y = int(x1 / self.scale), int(y1 / self.scale)
        orig_w, orig_h = int((x2 - x1) / self.scale), int((y2 - y1) / self.scale)
        self.current_rect = (orig_x, orig_y, orig_w, orig_h)
        self._redraw_rect()
        
    def clear(self):
        if self.rect_id:
            self.canvas.delete(self.rect_id)
        self.rect_id = None
        self.current_rect = None
        
    def confirm(self):
        self.on_confirm(self.current_rect)

class PDFWatermarkApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.withdraw()  # Hide main window during load

        self.title("PDF to Image Watermark Pro")
        self.geometry("1300x900")
        self.minsize(1100, 800)
        self.configure(fg_color=BG_COLOR)

        # 1. Show splash
        self.show_splash()

        # 2. Setup variables
        self.splash_status.configure(text="Зареждане на конфигурации...")
        self.splash_progress.set(0.3)
        self.splash.update()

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
        self.combine_pdf = ctk.BooleanVar(value=False)
        
        self.keep_original_size = ctk.BooleanVar(value=False)
        self.image_quality = ctk.IntVar(value=95)
        
        self.no_watermark = ctk.BooleanVar(value=False)
        self.recent_watermarks = []
        self.recent_wm_map = {}

        # 3. Load settings
        self.splash_status.configure(text="Зареждане на потребителски настройки...")
        self.splash_progress.set(0.5)
        self.splash.update()
        self.load_settings()

        # 4. Load images
        self.splash_status.configure(text="Зареждане на графични ресурси...")
        self.splash_progress.set(0.7)
        self.splash.update()
        self.load_images()

        # 5. Build UI
        self.splash_status.configure(text="Изграждане на потребителски интерфейс...")
        self.splash_progress.set(0.9)
        self.splash.update()
        self.setup_ui()
        
        # Ensure recent watermarks dropdown is populated & initial state synced
        if self.wm_path.get() and os.path.exists(self.wm_path.get()):
            self.add_recent_watermark(self.wm_path.get())
        else:
            self.update_recent_wm_dropdown()
        self.toggle_no_watermark()

        self.input_path.trace_add("write", lambda *args: self.update_interface_mode())
        self.input_mode.trace_add("write", lambda *args: self.update_interface_mode())
        self.update_interface_mode()

        self.protocol("WM_DELETE_WINDOW", self.on_close)

        # 6. Finalize loading
        self.splash_status.configure(text="Готово!")
        self.splash_progress.set(1.0)
        self.splash.update()

        # Short delay to see "Done"
        self.after(200, self._finish_startup)

    def show_splash(self):
        self.splash = ctk.CTkToplevel(self)
        self.splash.overrideredirect(True)
        self.splash.attributes("-topmost", True)
        
        # Center the window
        width = 450
        height = 250
        screen_w = self.splash.winfo_screenwidth()
        screen_h = self.splash.winfo_screenheight()
        x = (screen_w - width) // 2
        y = (screen_h - height) // 2
        self.splash.geometry(f"{width}x{height}+{x}+{y}")
        
        self.splash.configure(fg_color="#141619")
        
        frame = ctk.CTkFrame(self.splash, fg_color="#1F2228", corner_radius=15, border_width=2, border_color="#AF2324")
        frame.pack(fill="both", expand=True, padx=2, pady=2)
        
        title_lbl = ctk.CTkLabel(frame, text="PDF & Image Watermark Pro", font=ctk.CTkFont(family="Inter", size=22, weight="bold"), text_color="#FFFFFF")
        title_lbl.pack(pady=(45, 10))
        
        self.splash_status = ctk.CTkLabel(frame, text="Инициализиране на приложението...", font=ctk.CTkFont(family="Inter", size=13), text_color="#A0A5B0")
        self.splash_status.pack(pady=5)
        
        self.splash_progress = ctk.CTkProgressBar(frame, width=320, height=8, corner_radius=4, progress_color="#AF2324", fg_color="#2A2D34")
        self.splash_progress.pack(pady=(25, 20))
        self.splash_progress.set(0.1)
        
        self.splash.update()

    def _finish_startup(self):
        try:
            self.splash.destroy()
        except:
            pass
        self.deiconify()
        self.focus_force()

    def update_interface_mode(self):
        path = self.input_path.get().strip()
        mode = self.input_mode.get()
        
        is_pdf_mode = False
        is_image_mode = False
        is_folder_mode = (mode == "folder")
        
        valid_image_exts = (".png", ".jpg", ".jpeg", ".webp", ".tiff", ".tif")
        
        # 1. Detect the mode
        if not path or not os.path.exists(path):
            mode_text = "NO INPUT"
            badge_color = "#4A4D50"
            btn_text = "PROCESS"
        elif not is_folder_mode:
            # Single File Mode
            if path.lower().endswith(".pdf"):
                is_pdf_mode = True
                mode_text = "PDF MODE"
                badge_color = "#801C1D"
                btn_text = "PROCESS PDF"
            elif path.lower().endswith(valid_image_exts):
                is_image_mode = True
                mode_text = "IMAGE MODE"
                badge_color = "#1F538D" # Beautiful blue
                btn_text = "PROCESS IMAGE"
            else:
                mode_text = "UNKNOWN FILE"
                badge_color = "#7F8C8D"
                btn_text = "PROCESS"
        else:
            # Folder Mode
            try:
                files = os.listdir(path)
                has_pdf = any(f.lower().endswith(".pdf") and not f.startswith(".") for f in files)
                has_img = any(f.lower().endswith(valid_image_exts) and not f.startswith(".") for f in files)
            except Exception:
                has_pdf = False
                has_img = False
                
            if has_pdf and not has_img:
                is_pdf_mode = True
                mode_text = "BATCH PDFs"
                badge_color = "#AF2324" # Red
                btn_text = "PROCESS BATCH (PDFs)"
            elif has_img and not has_pdf:
                is_image_mode = True
                mode_text = "BATCH IMAGES"
                badge_color = "#2E7D32" # Green
                btn_text = "PROCESS BATCH (IMAGES)"
            elif has_pdf and has_img:
                is_pdf_mode = True
                is_image_mode = True
                mode_text = "BATCH MIXED"
                badge_color = "#E65100" # Orange
                btn_text = "PROCESS BATCH (MIXED)"
            else:
                mode_text = "EMPTY FOLDER"
                badge_color = "#555555"
                btn_text = "PROCESS BATCH"

        # 2. Update badge & button
        if hasattr(self, 'mode_badge'):
            self.mode_badge.configure(text=mode_text, fg_color=badge_color)
        if hasattr(self, 'process_btn'):
            self.process_btn.configure(text=btn_text)
            
        # 3. Dynamic label updates
        if hasattr(self, 'in_label'):
            if is_folder_mode:
                self.in_label.configure(text="Input Folder:")
            else:
                if is_pdf_mode:
                    self.in_label.configure(text="Input PDF:")
                elif is_image_mode:
                    self.in_label.configure(text="Input Image:")
                else:
                    self.in_label.configure(text="Input File:")

        # 4. Enable / Disable controls based on detected type
        # Page range is only for PDF
        if hasattr(self, 'page_entry'):
            if is_pdf_mode:
                self.page_entry.configure(state="normal", fg_color=FIELD_BG)
                self.page_lbl.configure(text_color=TEXT_COLOR)
            else:
                self.page_entry.configure(state="disabled", fg_color="#2A2D34")
                self.page_lbl.configure(text_color=MUTED_TEXT)
                
        # Subfolders per PDF is only for folder mode + PDF
        if hasattr(self, 'subfolder_chk'):
            if is_folder_mode and is_pdf_mode:
                self.subfolder_chk.configure(state="normal", text_color=TEXT_COLOR)
            else:
                self.subfolder_chk.configure(state="disabled", text_color=MUTED_TEXT)
                
        # Extract title is only for PDF
        if hasattr(self, 'extract_title_chk'):
            if is_pdf_mode:
                self.extract_title_chk.configure(state="normal", text_color=TEXT_COLOR)
            else:
                self.extract_title_chk.configure(state="disabled", text_color=MUTED_TEXT)
                
        # Combine output to PDF is only for folders
        if hasattr(self, 'combine_pdf_chk'):
            if is_folder_mode:
                self.combine_pdf_chk.configure(state="normal", text_color=TEXT_COLOR)
            else:
                self.combine_pdf_chk.configure(state="disabled", text_color=MUTED_TEXT)

    def load_settings(self):
        import json
        settings_file = os.path.join(os.path.dirname(__file__), "settings.json")
        if os.path.exists(settings_file):
            try:
                with open(settings_file, "r") as f:
                    s = json.load(f)
                    if "input_mode" in s: self.input_mode.set(s["input_mode"])
                    if "input_path" in s: self.input_path.set(s["input_path"])
                    if "wm_path" in s: self.wm_path.set(s["wm_path"])
                    if "output_dir" in s: self.output_dir.set(s["output_dir"])
                    if "page_range" in s: self.page_range.set(s["page_range"])
                    if "out_format" in s: self.out_format.set(s["out_format"])
                    if "target_kb" in s: self.target_kb.set(s["target_kb"])
                    if "out_width" in s: self.out_width.set(s["out_width"])
                    if "out_height" in s: self.out_height.set(s["out_height"])
                    if "keep_aspect" in s: self.keep_aspect.set(s["keep_aspect"])
                    if "size_val" in s: self.size_val.set(s["size_val"])
                    if "inset_val" in s: self.inset_val.set(s["inset_val"])
                    if "opacity_val" in s: self.opacity_val.set(s["opacity_val"])
                    if "rotation_val" in s: self.rotation_val.set(s["rotation_val"])
                    if "repeat_wm" in s: self.repeat_wm.set(s["repeat_wm"])
                    if "extract_title" in s: self.extract_title.set(s["extract_title"])
                    if "create_subfolders" in s: self.create_subfolders.set(s["create_subfolders"])
                    if "combine_pdf" in s: self.combine_pdf.set(s["combine_pdf"])
                    if "keep_original_size" in s: self.keep_original_size.set(s["keep_original_size"])
                    if "image_quality" in s: self.image_quality.set(s["image_quality"])
                    if "no_watermark" in s: self.no_watermark.set(s["no_watermark"])
                    if "recent_watermarks" in s: self.recent_watermarks = s["recent_watermarks"]
                    if "erase_rect" in s: self.erase_rect = tuple(s["erase_rect"]) if s["erase_rect"] else None
            except Exception as e:
                print("Error loading settings:", e)

    def on_close(self):
        import json
        settings_file = os.path.join(os.path.dirname(__file__), "settings.json")
        try:
            s = {
                "input_mode": self.input_mode.get(),
                "input_path": self.input_path.get(),
                "wm_path": self.wm_path.get(),
                "output_dir": self.output_dir.get(),
                "page_range": self.page_range.get(),
                "out_format": self.out_format.get(),
                "target_kb": self.target_kb.get(),
                "out_width": self.out_width.get(),
                "out_height": self.out_height.get(),
                "keep_aspect": self.keep_aspect.get(),
                "size_val": self.size_val.get(),
                "inset_val": self.inset_val.get(),
                "opacity_val": self.opacity_val.get(),
                "rotation_val": self.rotation_val.get(),
                "repeat_wm": self.repeat_wm.get(),
                "extract_title": self.extract_title.get(),
                "create_subfolders": self.create_subfolders.get(),
                "combine_pdf": self.combine_pdf.get(),
                "keep_original_size": self.keep_original_size.get(),
                "image_quality": self.image_quality.get(),
                "no_watermark": self.no_watermark.get(),
                "recent_watermarks": self.recent_watermarks,
                "erase_rect": self.erase_rect
            }
            with open(settings_file, "w") as f:
                json.dump(s, f)
        except Exception as e:
            print("Error saving settings:", e)
        self.destroy()

    def load_images(self):
        self.icons = {}
        
        # Dual-theme icons (white for dark theme, dark/black for light theme)
        dual_icons = ['folder', 'image', 'droplet', 'play', 'file-text', 'info', 'sun', 'help-circle', 'settings']
        for name in dual_icons:
            path_w = os.path.join('icons', f"{name}_white.png")
            path_d = os.path.join('icons', f"{name}_dark.png")
            
            # Map key to 'name_white' so setup_ui doesn't need to change
            key = f"{name}_white"
            if os.path.exists(path_w) and os.path.exists(path_d):
                self.icons[key] = ctk.CTkImage(light_image=Image.open(path_d), dark_image=Image.open(path_w), size=(20, 20))
                self.icons[f"{key}_sm"] = ctk.CTkImage(light_image=Image.open(path_d), dark_image=Image.open(path_w), size=(16, 16))
            elif os.path.exists(path_w):
                self.icons[key] = ctk.CTkImage(light_image=Image.open(path_w), dark_image=Image.open(path_w), size=(20, 20))
                self.icons[f"{key}_sm"] = ctk.CTkImage(light_image=Image.open(path_w), dark_image=Image.open(path_w), size=(16, 16))
            else:
                self.icons[key] = None
                self.icons[f"{key}_sm"] = None

        # Red icons (same for both themes)
        red_icons = ['zap_red', 'layout_red', 'check-circle_red', 'layers_red']
        for name in red_icons:
            path = os.path.join('icons', f"{name}.png")
            if os.path.exists(path):
                self.icons[name] = ctk.CTkImage(light_image=Image.open(path), dark_image=Image.open(path), size=(20, 20))
                self.icons[name + "_sm"] = ctk.CTkImage(light_image=Image.open(path), dark_image=Image.open(path), size=(16, 16))
            else:
                self.icons[name] = None
                self.icons[name + "_sm"] = None
                
        # Main logos
        logo_path = "dralat-studios-red.png"
        self.logo_img = ctk.CTkImage(light_image=Image.open(logo_path), size=(160, 60)) if os.path.exists(logo_path) else None
        
        big_icon_path = "ICON-512x512.png"
        if not os.path.exists(big_icon_path):
            big_icon_path = "ICON.png"
        self.big_icon = ctk.CTkImage(light_image=Image.open(big_icon_path), size=(80, 80)) if os.path.exists(big_icon_path) else None

    def setup_ui(self):
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)

        # ================== LEFT SIDEBAR ==================
        self.sidebar_frame = ctk.CTkFrame(self, width=220, fg_color=PANEL_COLOR, corner_radius=0)
        self.sidebar_frame.grid(row=0, column=0, sticky="nsew")
        self.sidebar_frame.grid_rowconfigure(6, weight=1)

        if self.logo_img:
            ctk.CTkLabel(self.sidebar_frame, image=self.logo_img, text="").grid(row=0, column=0, padx=20, pady=(30, 30))
        
        btn_style = {"fg_color": "transparent", "text_color": TEXT_COLOR, "hover_color": ("#E2E4E7", "#2A2D34"), "anchor": "w", "font": ctk.CTkFont(size=14)}
        active_btn_style = btn_style.copy()
        active_btn_style["fg_color"] = ACCENT_COLOR
        active_btn_style["text_color"] = "#FFFFFF"
        
        self.nav_btn1 = ctk.CTkButton(self.sidebar_frame, text=" Input & Output", image=self.icons.get('folder_white'), command=lambda: self.select_tab(1), **active_btn_style)
        self.nav_btn1.grid(row=1, column=0, padx=20, pady=5, sticky="ew")
        
        self.nav_btn2 = ctk.CTkButton(self.sidebar_frame, text=" Image Settings", image=self.icons.get('image_white'), command=lambda: self.select_tab(2), **btn_style)
        self.nav_btn2.grid(row=2, column=0, padx=20, pady=5, sticky="ew")
        
        self.nav_btn3 = ctk.CTkButton(self.sidebar_frame, text=" Watermark", image=self.icons.get('droplet_white'), command=lambda: self.select_tab(3), **btn_style)
        self.nav_btn3.grid(row=3, column=0, padx=20, pady=5, sticky="ew")

        self.nav_btn4 = ctk.CTkButton(self.sidebar_frame, text=" Process", image=self.icons.get('play_white'), command=lambda: self.select_tab(4), **btn_style)
        self.nav_btn4.grid(row=4, column=0, padx=20, pady=5, sticky="ew")
        
        # Bottom of sidebar
        bottom_frame = ctk.CTkFrame(self.sidebar_frame, fg_color="transparent")
        bottom_frame.grid(row=7, column=0, padx=20, pady=(20, 30), sticky="s")
        
        if self.big_icon:
            ctk.CTkLabel(bottom_frame, image=self.big_icon, text="").pack()
        ctk.CTkLabel(bottom_frame, text="PDF to Image\nWatermark Pro", font=ctk.CTkFont(weight="bold"), justify="center", text_color=TEXT_COLOR).pack(pady=(10, 20))
        
        icon_row = ctk.CTkFrame(bottom_frame, fg_color="transparent")
        icon_row.pack()
        
        def open_out():
            if os.path.exists(self.output_dir.get()):
                if platform.system() == 'Darwin':
                    subprocess.call(['open', self.output_dir.get()])
                elif platform.system() == 'Windows':
                    os.startfile(self.output_dir.get())
        
        ctk.CTkButton(icon_row, text="", image=self.icons.get('folder_white'), width=30, fg_color="transparent", hover_color=("#E2E4E7", "#2A2D34"), command=open_out).pack(side="left", padx=5)
        ctk.CTkButton(icon_row, text="", image=self.icons.get('file-text_white'), width=30, fg_color="transparent", hover_color=("#E2E4E7", "#2A2D34"), command=self.open_logs).pack(side="left", padx=5)
        ctk.CTkButton(icon_row, text="", image=self.icons.get('info_white'), width=30, fg_color="transparent", hover_color=("#E2E4E7", "#2A2D34"), command=self.show_about_popup).pack(side="left", padx=5)


        # ================== MAIN CONTENT ==================
        self.main_frame = ctk.CTkScrollableFrame(self, fg_color=BG_COLOR)
        self.main_frame.grid(row=0, column=1, sticky="nsew", padx=10, pady=0)
        self.main_frame.grid_columnconfigure(0, weight=1)
        
        # Card style
        card_kwargs = {"fg_color": PANEL_COLOR, "corner_radius": 15, "border_width": 0, "border_color": PANEL_COLOR}
        
        # Card 1: Input/Output
        self.card1 = ctk.CTkFrame(self.main_frame, **card_kwargs)
        self.card1.grid(row=0, column=0, sticky="ew", padx=20, pady=(20, 10))
        self.card1.grid_columnconfigure(1, weight=1)
        
        # Header with Title and Mode Badge
        header_f = ctk.CTkFrame(self.card1, fg_color="transparent")
        header_f.grid(row=0, column=0, columnspan=3, padx=20, pady=(20, 10), sticky="we")
        
        ctk.CTkLabel(header_f, text="Input & Output Files", font=ctk.CTkFont(weight="bold", size=16), text_color=TEXT_COLOR).pack(side="left")
        self.mode_badge = ctk.CTkLabel(header_f, text="NO INPUT", font=ctk.CTkFont(weight="bold", size=11), text_color="#FFFFFF", fg_color="#555555", corner_radius=10, height=22, width=90)
        self.mode_badge.pack(side="left", padx=15)
        
        mode_f = ctk.CTkFrame(self.card1, fg_color="transparent")
        mode_f.grid(row=1, column=1, columnspan=2, sticky="w", padx=20, pady=(0, 10))
        ctk.CTkRadioButton(mode_f, text="Single File", variable=self.input_mode, value="file", command=self.on_mode_change, fg_color=ACCENT_COLOR, hover_color=HOVER_COLOR, text_color=TEXT_COLOR).pack(side="left", padx=(0, 20))
        ctk.CTkRadioButton(mode_f, text="Folder (Batch)", variable=self.input_mode, value="folder", command=self.on_mode_change, fg_color=ACCENT_COLOR, hover_color=HOVER_COLOR, text_color=TEXT_COLOR).pack(side="left")
        
        self.subfolder_chk = ctk.CTkCheckBox(mode_f, text="Subfolders per PDF", variable=self.create_subfolders, fg_color=ACCENT_COLOR, hover_color=HOVER_COLOR, text_color=TEXT_COLOR)
        self.subfolder_chk.pack(side="left", padx=(20, 0))

        self.in_label = ctk.CTkLabel(self.card1, text="Input PDF:", text_color=TEXT_COLOR)
        self.in_label.grid(row=2, column=0, padx=20, pady=10, sticky="e")
        self.in_entry = ctk.CTkEntry(self.card1, textvariable=self.input_path, fg_color=FIELD_BG, text_color=TEXT_COLOR, border_width=1, border_color=BORDER_COLOR)
        self.in_entry.grid(row=2, column=1, padx=(0, 10), pady=10, sticky="we")
        ctk.CTkButton(self.card1, text="Browse", fg_color=ACCENT_COLOR, hover_color=HOVER_COLOR, command=self.select_input, width=80).grid(row=2, column=2, padx=20, pady=10)

        ctk.CTkLabel(self.card1, text="Watermark:", text_color=TEXT_COLOR).grid(row=3, column=0, padx=20, pady=(10, 2), sticky="e")
        self.wm_entry = ctk.CTkEntry(self.card1, textvariable=self.wm_path, fg_color=FIELD_BG, text_color=TEXT_COLOR, border_width=1, border_color=BORDER_COLOR)
        self.wm_entry.grid(row=3, column=1, padx=(0, 10), pady=(10, 2), sticky="we")
        self.wm_browse_btn = ctk.CTkButton(self.card1, text="Browse", fg_color=ACCENT_COLOR, hover_color=HOVER_COLOR, command=self.select_wm, width=80)
        self.wm_browse_btn.grid(row=3, column=2, padx=20, pady=(10, 2))

        wm_sub_f = ctk.CTkFrame(self.card1, fg_color="transparent")
        wm_sub_f.grid(row=4, column=1, columnspan=2, sticky="w", padx=(0, 20), pady=(2, 10))
        
        ctk.CTkLabel(wm_sub_f, text="Recent:", text_color=MUTED_TEXT).pack(side="left", padx=(0, 5))
        self.recent_wm_dropdown = ctk.CTkOptionMenu(wm_sub_f, values=["No recent watermarks"], command=self.on_recent_wm_select, fg_color=FIELD_BG, button_color=FIELD_BG, text_color=TEXT_COLOR, button_hover_color=("#E2E4E7", "#2A2D34"), width=160)
        self.recent_wm_dropdown.pack(side="left", padx=(0, 15))

        self.no_wm_cb = ctk.CTkCheckBox(wm_sub_f, text="No Watermark (Skip)", variable=self.no_watermark, command=self.toggle_no_watermark, fg_color=ACCENT_COLOR, hover_color=HOVER_COLOR, text_color=TEXT_COLOR)
        self.no_wm_cb.pack(side="left")

        ctk.CTkLabel(self.card1, text="Output Folder:", text_color=TEXT_COLOR).grid(row=5, column=0, padx=20, pady=10, sticky="e")
        ctk.CTkEntry(self.card1, textvariable=self.output_dir, fg_color=FIELD_BG, text_color=TEXT_COLOR, border_width=1, border_color=BORDER_COLOR).grid(row=5, column=1, padx=(0, 10), pady=10, sticky="we")
        ctk.CTkButton(self.card1, text="Browse", fg_color=ACCENT_COLOR, hover_color=HOVER_COLOR, command=self.select_out_dir, width=80).grid(row=5, column=2, padx=20, pady=10)

        # Pages & Eraser
        self.page_lbl = ctk.CTkLabel(self.card1, text="Pages:", text_color=TEXT_COLOR)
        self.page_lbl.grid(row=6, column=0, padx=20, pady=(10, 20), sticky="e")
        page_f = ctk.CTkFrame(self.card1, fg_color="transparent")
        page_f.grid(row=6, column=1, columnspan=2, sticky="we", padx=(0, 20), pady=(10, 20))
        self.page_entry = ctk.CTkEntry(page_f, textvariable=self.page_range, placeholder_text="all", width=100, fg_color=FIELD_BG, text_color=TEXT_COLOR, border_width=1, border_color=BORDER_COLOR)
        self.page_entry.pack(side="left")
        
        ctk.CTkButton(page_f, text="Magic Eraser", command=self.open_eraser, width=120, fg_color="transparent", border_width=1, border_color=BORDER_COLOR, text_color=TEXT_COLOR, hover_color=("#E2E4E7", "#2A2D34")).pack(side="left", padx=(20, 10))
        self.erase_lbl = ctk.CTkLabel(page_f, text="Not Set", text_color=MUTED_TEXT)
        self.erase_lbl.pack(side="left")


        # Card 2: Format & Size
        self.card2 = ctk.CTkFrame(self.main_frame, **card_kwargs)
        self.card2.grid(row=1, column=0, sticky="ew", padx=20, pady=10)
        self.card2.grid_columnconfigure(1, weight=1)
        
        ctk.CTkLabel(self.card2, text="Image Settings", font=ctk.CTkFont(weight="bold", size=16), text_color=TEXT_COLOR).grid(row=0, column=0, columnspan=3, padx=20, pady=(20, 10), sticky="w")
        
        fmt_f = ctk.CTkFrame(self.card2, fg_color="transparent")
        fmt_f.grid(row=1, column=0, columnspan=3, sticky="w", padx=20, pady=5)
        
        ctk.CTkLabel(fmt_f, text="Format:", text_color=TEXT_COLOR).pack(side="left", padx=(0,10))
        ctk.CTkOptionMenu(fmt_f, values=["WebP", "JPEG", "PNG"], variable=self.out_format, fg_color=FIELD_BG, button_color=FIELD_BG, text_color=TEXT_COLOR, button_hover_color=("#E2E4E7", "#2A2D34")).pack(side="left", padx=(0,20))
        
        self.extract_title_chk = ctk.CTkCheckBox(fmt_f, text="Extract Title for Filename", variable=self.extract_title, fg_color=ACCENT_COLOR, hover_color=HOVER_COLOR, text_color=TEXT_COLOR)
        self.extract_title_chk.pack(side="left", padx=10)
        
        self.combine_pdf_chk = ctk.CTkCheckBox(fmt_f, text="Combine output into PDF", variable=self.combine_pdf, fg_color=ACCENT_COLOR, hover_color=HOVER_COLOR, text_color=TEXT_COLOR)
        self.combine_pdf_chk.pack(side="left", padx=10)
        
        size_f = ctk.CTkFrame(self.card2, fg_color="transparent")
        size_f.grid(row=2, column=0, columnspan=3, sticky="w", padx=20, pady=(10, 20))

        self.orig_size_cb = ctk.CTkCheckBox(size_f, text="Keep Original Size", variable=self.keep_original_size, command=self.toggle_original_size, fg_color=ACCENT_COLOR, hover_color=HOVER_COLOR, text_color=TEXT_COLOR)
        self.orig_size_cb.pack(side="left", padx=(0, 15))

        self.size_options_f = ctk.CTkFrame(size_f, fg_color="transparent")
        self.size_options_f.pack(side="left")
        
        ctk.CTkLabel(self.size_options_f, text="Target KB:", text_color=TEXT_COLOR).pack(side="left", padx=(0,5))
        ctk.CTkEntry(self.size_options_f, textvariable=self.target_kb, width=60, fg_color=FIELD_BG, text_color=TEXT_COLOR, border_width=1, border_color=BORDER_COLOR).pack(side="left", padx=(0,15))
        
        ctk.CTkLabel(self.size_options_f, text="W:", text_color=TEXT_COLOR).pack(side="left", padx=(0,5))
        ctk.CTkEntry(self.size_options_f, textvariable=self.out_width, width=60, fg_color=FIELD_BG, text_color=TEXT_COLOR, border_width=1, border_color=BORDER_COLOR).pack(side="left", padx=(0,10))
        
        ctk.CTkLabel(self.size_options_f, text="H:", text_color=TEXT_COLOR).pack(side="left", padx=(0,5))
        self.height_entry = ctk.CTkEntry(self.size_options_f, textvariable=self.out_height, width=60, fg_color=FIELD_BG, text_color=TEXT_COLOR, border_width=1, border_color=BORDER_COLOR)
        self.height_entry.pack(side="left", padx=(0,15))
        
        self.aspect_cb = ctk.CTkCheckBox(self.size_options_f, text="Keep Aspect", variable=self.keep_aspect, command=self.toggle_aspect, fg_color=ACCENT_COLOR, hover_color=HOVER_COLOR, text_color=TEXT_COLOR)
        self.aspect_cb.pack(side="left")

        self.quality_f = ctk.CTkFrame(size_f, fg_color="transparent")
        
        ctk.CTkLabel(self.quality_f, text="Quality:", text_color=TEXT_COLOR).pack(side="left", padx=(0,5))
        qual_sl = ctk.CTkSlider(self.quality_f, from_=1, to=100, command=lambda v: self.update_lbl(self.qual_lbl, v, "%"), button_color=ACCENT_COLOR, button_hover_color=HOVER_COLOR, progress_color=ACCENT_COLOR, width=100)
        qual_sl.set(self.image_quality.get())
        qual_sl.pack(side="left", padx=10)
        qual_sl.configure(variable=self.image_quality)
        self.qual_lbl = ctk.CTkLabel(self.quality_f, text=f"{self.image_quality.get()}%", width=40, text_color=TEXT_COLOR)
        self.qual_lbl.pack(side="left")

        self.toggle_aspect()
        self.toggle_original_size()


        # Card 3: Watermark
        self.card3 = ctk.CTkFrame(self.main_frame, **card_kwargs)
        self.card3.grid(row=2, column=0, sticky="ew", padx=20, pady=10)
        self.card3.grid_columnconfigure(1, weight=1)
        
        ctk.CTkLabel(self.card3, text="Watermark Appearance", font=ctk.CTkFont(weight="bold", size=16), text_color=TEXT_COLOR).grid(row=0, column=0, columnspan=3, padx=20, pady=(20, 10), sticky="w")
        
        # Sliders
        sl_props = {"button_color": ACCENT_COLOR, "button_hover_color": HOVER_COLOR, "progress_color": ACCENT_COLOR}
        
        ctk.CTkLabel(self.card3, text="Size", text_color=TEXT_COLOR).grid(row=1, column=0, padx=20, pady=5, sticky="e")
        sz_sl = ctk.CTkSlider(self.card3, from_=5, to=100, command=lambda v: self.update_lbl(self.sz_lbl, v, "%"), **sl_props)
        sz_sl.set(self.size_val.get())
        sz_sl.grid(row=1, column=1, padx=10, pady=5, sticky="we")
        sz_sl.configure(variable=self.size_val)
        self.sz_lbl = ctk.CTkLabel(self.card3, text=f"{self.size_val.get()}%", width=40, text_color=TEXT_COLOR)
        self.sz_lbl.grid(row=1, column=2, padx=20, pady=5, sticky="w")

        ctk.CTkLabel(self.card3, text="Inset", text_color=TEXT_COLOR).grid(row=2, column=0, padx=20, pady=5, sticky="e")
        ins_sl = ctk.CTkSlider(self.card3, from_=0, to=300, command=lambda v: self.update_lbl(self.ins_lbl, v, "px"), **sl_props)
        ins_sl.set(self.inset_val.get())
        ins_sl.grid(row=2, column=1, padx=10, pady=5, sticky="we")
        ins_sl.configure(variable=self.inset_val)
        self.ins_lbl = ctk.CTkLabel(self.card3, text=f"{self.inset_val.get()}px", width=40, text_color=TEXT_COLOR)
        self.ins_lbl.grid(row=2, column=2, padx=20, pady=5, sticky="w")

        ctk.CTkLabel(self.card3, text="Opacity", text_color=TEXT_COLOR).grid(row=3, column=0, padx=20, pady=5, sticky="e")
        op_sl = ctk.CTkSlider(self.card3, from_=5, to=100, command=lambda v: self.update_lbl(self.op_lbl, v, "%"), **sl_props)
        op_sl.set(self.opacity_val.get())
        op_sl.grid(row=3, column=1, padx=10, pady=5, sticky="we")
        op_sl.configure(variable=self.opacity_val)
        self.op_lbl = ctk.CTkLabel(self.card3, text=f"{self.opacity_val.get()}%", width=40, text_color=TEXT_COLOR)
        self.op_lbl.grid(row=3, column=2, padx=20, pady=5, sticky="w")
        
        ctk.CTkLabel(self.card3, text="Rotation", text_color=TEXT_COLOR).grid(row=4, column=0, padx=20, pady=5, sticky="e")
        rot_sl = ctk.CTkSlider(self.card3, from_=-180, to=180, command=lambda v: self.update_lbl(self.rot_lbl, v, "°"), **sl_props)
        rot_sl.set(self.rotation_val.get())
        rot_sl.grid(row=4, column=1, padx=10, pady=5, sticky="we")
        rot_sl.configure(variable=self.rotation_val)
        self.rot_lbl = ctk.CTkLabel(self.card3, text=f"{self.rotation_val.get()}°", width=40, text_color=TEXT_COLOR)
        self.rot_lbl.grid(row=4, column=2, padx=20, pady=5, sticky="w")

        # Position & Repeat
        pos_f = ctk.CTkFrame(self.card3, fg_color="transparent")
        pos_f.grid(row=5, column=1, columnspan=2, sticky="w", padx=10, pady=(10, 20))
        self.pos_grid = PositionGrid(pos_f)
        self.pos_grid.pack(side="left", padx=(0, 20))
        ctk.CTkCheckBox(pos_f, text="Tiling Mode (Repeat)", variable=self.repeat_wm, command=self.toggle_repeat, fg_color=ACCENT_COLOR, hover_color=HOVER_COLOR, text_color=TEXT_COLOR).pack(side="left")


        # ================== RIGHT PANE ==================
        self.right_frame = ctk.CTkFrame(self, width=280, fg_color=PANEL_COLOR, corner_radius=0)
        self.right_frame.grid(row=0, column=2, sticky="nsew")
        self.right_frame.grid_rowconfigure(3, weight=1)

        # Top Icons
        top_icons = ctk.CTkFrame(self.right_frame, fg_color="transparent")
        top_icons.grid(row=0, column=0, sticky="e", padx=20, pady=20)
        
        ctk.CTkButton(top_icons, text="", image=self.icons.get('sun_white_sm'), width=28, height=28, fg_color="transparent", hover_color=("#E2E4E7", "#2A2D34"), command=self.toggle_mode).pack(side="left", padx=2)
        ctk.CTkButton(top_icons, text="", image=self.icons.get('help-circle_white_sm'), width=28, height=28, fg_color="transparent", hover_color=("#E2E4E7", "#2A2D34"), command=self.show_help_popup).pack(side="left", padx=2)
        ctk.CTkButton(top_icons, text="", image=self.icons.get('settings_white_sm'), width=28, height=28, fg_color="transparent", hover_color=("#E2E4E7", "#2A2D34"), command=self.show_settings_popup).pack(side="left", padx=2)

        # Preview Panel (Separated visually)
        self.preview_panel = ctk.CTkFrame(self.right_frame, fg_color="transparent")
        self.preview_panel.grid(row=1, column=0, padx=20, pady=(0, 10), sticky="nsew")
        self.preview_panel.grid_rowconfigure(0, weight=1)
        self.preview_panel.grid_columnconfigure(0, weight=1)
        
        preview_box = ctk.CTkFrame(self.preview_panel, fg_color=BG_COLOR, corner_radius=10, border_width=1, border_color=BORDER_COLOR)
        preview_box.grid(row=0, column=0, sticky="nsew", pady=(0, 10))
        preview_box.grid_rowconfigure(0, weight=1)
        preview_box.grid_columnconfigure(0, weight=1)
        
        if self.big_icon:
            self.preview_lbl = ctk.CTkLabel(preview_box, text="", image=self.big_icon)
            self.preview_lbl.grid(row=0, column=0)
        
        self.preview_btn = ctk.CTkButton(self.preview_panel, text="Preview Design", fg_color="transparent", border_width=2, border_color=ACCENT_COLOR, text_color=ACCENT_COLOR, hover_color=("#E2E4E7", "#2A2D34"), command=self.preview)
        self.preview_btn.grid(row=1, column=0, sticky="ew")

        # Divider line
        divider = ctk.CTkFrame(self.right_frame, height=2, fg_color=CARD_BORDER)
        divider.grid(row=2, column=0, padx=20, pady=10, sticky="ew")

        # Process & Info Panel
        self.process_panel = ctk.CTkFrame(self.right_frame, fg_color="transparent", border_width=0, border_color=PANEL_COLOR)
        self.process_panel.grid(row=3, column=0, padx=20, pady=(10, 20), sticky="nsew")
        self.process_panel.grid_columnconfigure(0, weight=1)
        
        # Quick Info Card (With bordered container)
        info_card = ctk.CTkFrame(self.process_panel, fg_color=PANEL_COLOR, corner_radius=12, border_width=1, border_color=BORDER_COLOR)
        info_card.grid(row=0, column=0, sticky="ew", pady=(0, 15))
        
        info_inner = ctk.CTkFrame(info_card, fg_color="transparent")
        info_inner.pack(padx=12, pady=12, fill="both", expand=True)
        
        ctk.CTkLabel(info_inner, text="Quick Info", font=ctk.CTkFont(weight="bold", size=14), text_color=TEXT_COLOR).pack(anchor="w", pady=(0, 10))
        
        def add_info_row(icon_name, title, desc):
            row = ctk.CTkFrame(info_inner, fg_color="transparent")
            row.pack(fill="x", pady=5)
            ctk.CTkLabel(row, text="", image=self.icons.get(f'{icon_name}_red_sm')).pack(side="left", padx=(0, 10), anchor="n")
            text_frame = ctk.CTkFrame(row, fg_color="transparent")
            text_frame.pack(side="left", fill="x", expand=True)
            ctk.CTkLabel(text_frame, text=title, font=ctk.CTkFont(weight="bold", size=12), text_color=TEXT_COLOR).pack(anchor="w")
            ctk.CTkLabel(text_frame, text=desc, font=ctk.CTkFont(size=11), text_color=MUTED_TEXT).pack(anchor="w")

        add_info_row("zap", "Batch Processing", "Process multiple PDFs fast")
        add_info_row("layout", "Smart Eraser", "Remove existing elements")
        add_info_row("check-circle", "Auto OCR", "Extract title for filenames")
        add_info_row("layers", "Multi-layer", "Tile or place precisely")
        
        self.process_btn = ctk.CTkButton(self.process_panel, text="PROCESS PDF", fg_color=ACCENT_COLOR, hover_color=HOVER_COLOR, height=45, font=ctk.CTkFont(weight="bold", size=15), command=self.start_processing)
        self.process_btn.grid(row=1, column=0, sticky="ew", pady=(5, 5))
        
        status_row = ctk.CTkFrame(self.process_panel, fg_color="transparent")
        status_row.grid(row=2, column=0, sticky="ew", pady=(10, 10))
        status_row.columnconfigure(1, weight=1)
        
        self.status_label = ctk.CTkLabel(status_row, text="● Ready", text_color=ACCENT_COLOR, font=ctk.CTkFont(size=12, weight="bold"))
        self.status_label.grid(row=0, column=0, padx=(0, 10), sticky="w")
        
        self.progress_bar = ctk.CTkProgressBar(status_row, mode="determinate", progress_color=ACCENT_COLOR, height=6)
        self.progress_bar.grid(row=0, column=1, sticky="ew")
        self.progress_bar.set(0)

    def select_tab(self, idx):
        # Reset buttons styling
        btn_style = {"fg_color": "transparent", "text_color": TEXT_COLOR}
        active_btn_style = {"fg_color": ACCENT_COLOR, "text_color": "#FFFFFF"}
        
        self.nav_btn1.configure(**(active_btn_style if idx == 1 else btn_style))
        self.nav_btn2.configure(**(active_btn_style if idx == 2 else btn_style))
        self.nav_btn3.configure(**(active_btn_style if idx == 3 else btn_style))
        self.nav_btn4.configure(**(active_btn_style if idx == 4 else btn_style))
        
        # Reset card borders
        self.card1.configure(border_width=0, border_color=PANEL_COLOR)
        self.card2.configure(border_width=0, border_color=PANEL_COLOR)
        self.card3.configure(border_width=0, border_color=PANEL_COLOR)
        
        # Highlight and scroll
        if idx == 1:
            self.card1.configure(border_width=2, border_color=ACCENT_COLOR)
            self.main_frame._parent_canvas.yview_moveto(0.0)
        elif idx == 2:
            self.card2.configure(border_width=2, border_color=ACCENT_COLOR)
            self.main_frame._parent_canvas.yview_moveto(0.35)
        elif idx == 3:
            self.card3.configure(border_width=2, border_color=ACCENT_COLOR)
            self.main_frame._parent_canvas.yview_moveto(0.7)
        elif idx == 4:
            # Highlight process panel in right frame
            self.main_frame._parent_canvas.yview_moveto(1.0)
            self.process_panel.configure(border_width=1, border_color=ACCENT_COLOR)
            self.after(1500, lambda: self.process_panel.configure(border_width=0))

    def toggle_mode(self):
        current = ctk.get_appearance_mode()
        ctk.set_appearance_mode("Light" if current == "Dark" else "Dark")

    def _close_middle_panel(self):
        if hasattr(self, 'current_middle_panel') and self.current_middle_panel:
            self.current_middle_panel.grid_forget()
            self.current_middle_panel.destroy()
            self.current_middle_panel = None
            self.current_middle_panel_name = None
        self.main_frame.grid(row=0, column=1, sticky="nsew", padx=10, pady=0)

    def _toggle_middle_panel(self, panel_name, build_func):
        if hasattr(self, 'current_middle_panel_name') and self.current_middle_panel_name == panel_name:
            self._close_middle_panel()
            return
        self._close_middle_panel()
        self.main_frame.grid_forget()
        self.current_middle_panel_name = panel_name
        self.current_middle_panel = ctk.CTkFrame(self, fg_color=BG_COLOR)
        self.current_middle_panel.grid(row=0, column=1, sticky="nsew", padx=10, pady=20)
        build_func(self.current_middle_panel)

    def show_help_popup(self):
        def build(parent):
            frame = ctk.CTkFrame(parent, fg_color=PANEL_COLOR, corner_radius=15)
            frame.pack(fill="both", expand=True, padx=15, pady=15)
            
            ctk.CTkLabel(frame, text="How to Use PDF to Image Watermark Pro", font=ctk.CTkFont(weight="bold", size=16), text_color=ACCENT_COLOR).pack(pady=(15, 10))
            
            help_text = (
                "• Input: Select a PDF file or folder containing multiple PDFs.\n"
                "• Watermark: Supports SVG (vector) and PNG images.\n"
                "• Target KB: Limits the output file size (compresses quality automatically).\n"
                "• Keep Aspect: Preserves image proportions based on target width.\n"
                "• Magic Eraser: Highlights an area to paint over and remove (e.g. logos).\n"
                "• Process: Watermarks PDF pages and saves them to outputs folder."
            )
            ctk.CTkLabel(frame, text=help_text, font=ctk.CTkFont(size=12), justify="left", text_color=TEXT_COLOR).pack(padx=20, pady=10)
            ctk.CTkButton(frame, text="Close", fg_color=ACCENT_COLOR, hover_color=HOVER_COLOR, command=self._close_middle_panel).pack(pady=10)
            
        self._toggle_middle_panel("help", build)

    def show_settings_popup(self):
        def build(parent):
            frame = ctk.CTkFrame(parent, fg_color=PANEL_COLOR, corner_radius=15)
            frame.pack(fill="both", expand=True, padx=15, pady=15)
            
            ctk.CTkLabel(frame, text="Application Settings", font=ctk.CTkFont(weight="bold", size=16), text_color=ACCENT_COLOR).pack(pady=(10, 5))
            
            c1 = ctk.CTkCheckBox(frame, text="Enable Hardware Acceleration", fg_color=ACCENT_COLOR, hover_color=HOVER_COLOR, text_color=TEXT_COLOR)
            c1.pack(pady=5, anchor="w", padx=30)
            c1.select()
            c2 = ctk.CTkCheckBox(frame, text="Auto-open output folder on finish", fg_color=ACCENT_COLOR, hover_color=HOVER_COLOR, text_color=TEXT_COLOR)
            c2.pack(pady=5, anchor="w", padx=30)
            c2.select()
            
            ctk.CTkButton(frame, text="Save Settings", fg_color=ACCENT_COLOR, hover_color=HOVER_COLOR, command=self._close_middle_panel).pack(pady=15)
            
        self._toggle_middle_panel("settings", build)

    def log_app_error(self, msg):
        import datetime
        log_file = os.path.join(os.path.dirname(__file__), "app_error.log")
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(f"[{timestamp}] {msg}\n")
        except Exception:
            pass

    def open_logs(self):
        def build(parent):
            frame = ctk.CTkFrame(parent, fg_color=PANEL_COLOR, corner_radius=15)
            frame.pack(fill="both", expand=True, padx=15, pady=15)
            
            ctk.CTkLabel(frame, text="Log History", font=ctk.CTkFont(weight="bold", size=16), text_color=ACCENT_COLOR).pack(pady=(10, 5))
            
            log_box = ctk.CTkTextbox(frame, fg_color=FIELD_BG, text_color=TEXT_COLOR, font=ctk.CTkFont(family="Courier", size=12))
            log_box.pack(fill="both", expand=True, padx=15, pady=10)
            
            log_file = os.path.join(os.path.dirname(__file__), "app_error.log")
            log_box.insert("0.0", "--- Application Started ---\n")
            log_box.insert("end", f"Current Output directory: {self.output_dir.get()}\n\n")
            
            if os.path.exists(log_file):
                try:
                    with open(log_file, "r", encoding="utf-8") as f:
                        log_content = f.read()
                    log_box.insert("end", "--- Error Logs ---\n" + log_content)
                except Exception as e:
                    log_box.insert("end", f"Error reading log file: {e}\n")
            else:
                log_box.insert("end", "No errors recorded.\n")
                
            log_box.configure(state="disabled")
            
            def clear_logs():
                if os.path.exists(log_file):
                    try:
                        os.remove(log_file)
                    except Exception:
                        pass
                self._close_middle_panel()
                self.open_logs()
                
            btn_frame = ctk.CTkFrame(frame, fg_color="transparent")
            btn_frame.pack(pady=10)
            ctk.CTkButton(btn_frame, text="Clear Logs", fg_color="transparent", border_width=1, border_color=BORDER_COLOR, text_color=TEXT_COLOR, hover_color=("#E2E4E7", "#2A2D34"), command=clear_logs).pack(side="left", padx=5)
            ctk.CTkButton(btn_frame, text="Close", fg_color=ACCENT_COLOR, hover_color=HOVER_COLOR, command=self._close_middle_panel).pack(side="left", padx=5)
            
        self._toggle_middle_panel("logs", build)

    def show_about_popup(self):
        def build(parent):
            frame = ctk.CTkFrame(parent, fg_color=PANEL_COLOR, corner_radius=15)
            frame.pack(fill="both", expand=True, padx=15, pady=15)
            
            ctk.CTkLabel(frame, text="DRALART STUDIOS", font=ctk.CTkFont(weight="bold", size=18), text_color=ACCENT_COLOR).pack(pady=(15, 5))
            ctk.CTkLabel(frame, text="PDF to Image Watermark Pro\nVersion 3.1.0", font=ctk.CTkFont(weight="bold", size=13), text_color=TEXT_COLOR).pack(pady=2)
            ctk.CTkLabel(frame, text="© 2026 DRALART Studios. All rights reserved.\nDesigned for fast and professional PDF watermarking.", font=ctk.CTkFont(size=12), text_color=MUTED_TEXT, justify="center").pack(pady=10)
            
            ctk.CTkButton(frame, text="Close", fg_color=ACCENT_COLOR, hover_color=HOVER_COLOR, command=self._close_middle_panel).pack(pady=10)
            
        self._toggle_middle_panel("about", build)


    def open_eraser(self):
        s = self.get_settings()
        if not s or not os.path.exists(s['input']):
            self.status_label.configure(text="Error: Valid input PDF required", text_color="#AF2324")
            return
            
        import fitz
        target_pdf = s['input']
        if s['mode'] == 'folder':
            pdfs = [os.path.join(s['input'], f) for f in os.listdir(s['input']) if f.lower().endswith(".pdf")]
            if not pdfs:
                self.status_label.configure(text="Error: No PDFs found", text_color="#AF2324")
                return
            target_pdf = pdfs[0]
            
        doc = fitz.open(target_pdf)
        page = doc.load_page(0)
        mat = fitz.Matrix(2.0, 2.0)
        pix = page.get_pixmap(matrix=mat)
        img = Image.open(io.BytesIO(pix.tobytes("jpg"))).convert("RGB")
        doc.close()
        
        self.main_frame.grid_forget()
        self.eraser_panel = EraserPanel(self, img, self.confirm_eraser, self.cancel_eraser)
        self.eraser_panel.grid(row=0, column=1, sticky="nsew", padx=10, pady=20)
        
    def confirm_eraser(self, rect):
        self.set_eraser_rect(rect)
        self.eraser_panel.grid_forget()
        self.eraser_panel.destroy()
        self.main_frame.grid(row=0, column=1, sticky="nsew", padx=10, pady=0)
        
    def cancel_eraser(self):
        self.eraser_panel.grid_forget()
        self.eraser_panel.destroy()
        self.main_frame.grid(row=0, column=1, sticky="nsew", padx=10, pady=0)
        
    def set_eraser_rect(self, rect):
        self.erase_rect = rect
        if rect:
            self.erase_lbl.configure(text=f"Set: {rect[2]}x{rect[3]}", text_color="#28A745")
        else:
            self.erase_lbl.configure(text="Not Set", text_color="gray")

    def on_mode_change(self):
        self.update_interface_mode()
            
    def toggle_aspect(self):
        if self.keep_aspect.get():
            self.height_entry.configure(state="disabled", fg_color=BG_COLOR)
        else:
            self.height_entry.configure(state="normal", fg_color=BG_COLOR)

    def toggle_original_size(self):
        if self.keep_original_size.get():
            self.size_options_f.pack_forget()
            self.quality_f.pack(side="left")
        else:
            self.quality_f.pack_forget()
            self.size_options_f.pack(side="left")
            
    def toggle_repeat(self):
        self.pos_grid.set_disabled(self.repeat_wm.get())

    def update_lbl(self, lbl, val, suffix):
        lbl.configure(text=f"{int(val)}{suffix}")

    def toggle_no_watermark(self):
        state = "disabled" if self.no_watermark.get() else "normal"
        if hasattr(self, 'wm_entry'): self.wm_entry.configure(state=state)
        if hasattr(self, 'wm_browse_btn'): self.wm_browse_btn.configure(state=state)
        if hasattr(self, 'recent_wm_dropdown'): self.recent_wm_dropdown.configure(state=state)

    def on_recent_wm_select(self, choice):
        if not hasattr(self, 'recent_wm_map') or choice not in self.recent_wm_map:
            return
        full_path = self.recent_wm_map[choice]
        if os.path.exists(full_path):
            self.wm_path.set(full_path)
            if self.no_watermark.get():
                self.no_watermark.set(False)
                self.toggle_no_watermark()

    def update_recent_wm_dropdown(self):
        self.recent_watermarks = [p for p in self.recent_watermarks if os.path.exists(p)]
        if not self.recent_watermarks:
            values = ["No recent watermarks"]
            self.recent_wm_map = {}
        else:
            self.recent_wm_map = {}
            values = []
            for p in self.recent_watermarks:
                name = os.path.basename(p)
                if name in self.recent_wm_map:
                    parent = os.path.basename(os.path.dirname(p))
                    name = f"{parent}/{name}"
                self.recent_wm_map[name] = p
                values.append(name)
        
        if hasattr(self, 'recent_wm_dropdown'):
            self.recent_wm_dropdown.configure(values=values)
            current_p = self.wm_path.get()
            if current_p and current_p in self.recent_watermarks:
                for k, v in self.recent_wm_map.items():
                    if v == current_p:
                        self.recent_wm_dropdown.set(k)
                        break
            elif values:
                self.recent_wm_dropdown.set(values[0])

    def add_recent_watermark(self, path):
        if not path or not os.path.exists(path):
            return
        if path in self.recent_watermarks:
            self.recent_watermarks.remove(path)
        self.recent_watermarks.insert(0, path)
        self.recent_watermarks = self.recent_watermarks[:10]
        self.update_recent_wm_dropdown()

    def select_input(self):
        if self.input_mode.get() == "file":
            path = filedialog.askopenfilename(filetypes=[("PDF & Images", "*.pdf *.png *.jpg *.jpeg *.webp *.tiff *.tif"), ("All files", "*.*")])
        else:
            path = filedialog.askdirectory()
        if path:
            self.input_path.set(path)

    def select_wm(self):
        path = filedialog.askopenfilename(filetypes=[("Image files", "*.svg *.png *.jpg *.jpeg *.webp"), ("All files", "*.*")])
        if path:
            self.wm_path.set(path)
            self.add_recent_watermark(path)
            if self.no_watermark.get():
                self.no_watermark.set(False)
                self.toggle_no_watermark()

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
            "create_subfolders": self.create_subfolders.get(),
            "combine_pdf": self.combine_pdf.get(),
            "keep_original_size": self.keep_original_size.get(),
            "image_quality": self.image_quality.get(),
            "no_watermark": self.no_watermark.get()
        }

    def preview(self):
        s = self.get_settings()
        if not s:
            self.status_label.configure(text="Error: Invalid numbers.", text_color="#AF2324")
            return
            
        if not os.path.exists(s['input']):
            self.status_label.configure(text="Error: Select Input File/Folder.", text_color="#AF2324")
            return

        if s['mode'] == 'folder' and not os.path.isdir(s['input']):
            self.status_label.configure(text="Error: Selected path is not a folder.", text_color="#AF2324")
            return
        if s['mode'] == 'file' and not os.path.isfile(s['input']):
            self.status_label.configure(text="Error: Selected path is not a file.", text_color="#AF2324")
            return

        if not s.get('no_watermark', False) and not os.path.exists(s['wm']):
            self.status_label.configure(text="Error: Select Watermark Image.", text_color="#AF2324")
            return
            
        target_pdf = s['input']
        if s['mode'] == 'folder':
            valid_exts = (".pdf", ".png", ".jpg", ".jpeg", ".webp", ".tiff", ".tif")
            try:
                pdfs = [os.path.join(s['input'], f) for f in os.listdir(s['input']) if f.lower().endswith(valid_exts) and not f.startswith(".")]
            except Exception as e:
                import traceback
                self.log_app_error("Error listing directory for preview:\n" + traceback.format_exc())
                self.status_label.configure(text="Error reading input folder.", text_color="#AF2324")
                return
                
            if not pdfs:
                self.status_label.configure(text="Error: No valid files found in folder.", text_color="#AF2324")
                return
            target_pdf = pdfs[0]

        self.preview_btn.configure(state="disabled")
        self.process_btn.configure(state="disabled")
        self.status_label.configure(text="Generating Preview...", text_color="#DCE4EE")
        
        thread = threading.Thread(target=self._run_preview, args=(s, target_pdf))
        thread.start()

    def _run_preview(self, s, pdf_path):
        temp_wm = "temp_wm.png"
        preview_out = "preview_temp.png"
        try:
            img = self._create_watermarked_image(pdf_path, 0, s, temp_wm)
            
            # Create a thumbnail for the right pane preview
            img.thumbnail((300, 300), Image.Resampling.LANCZOS)
            tk_preview = ctk.CTkImage(light_image=img, size=(img.width, img.height))
            self.after(0, lambda: self.preview_lbl.configure(image=tk_preview))
            
            self.update_status("Preview generated.", "#28A745")
        except Exception as e:
            self.update_status("Preview Error", "#AF2324")
            import traceback
            self.log_app_error("Preview error traceback:\n" + traceback.format_exc())
            print(e)
        finally:
            self.after(0, lambda: self.preview_btn.configure(state="normal"))
            self.after(0, lambda: self.process_btn.configure(state="normal"))

    def start_processing(self):
        s = self.get_settings()
        if not s:
            self.status_label.configure(text="Error: Invalid numbers.", text_color="#AF2324")
            return
            
        if not os.path.exists(s['input']):
            self.status_label.configure(text="Error: Select Input File/Folder.", text_color="#AF2324")
            return

        if s['mode'] == 'folder' and not os.path.isdir(s['input']):
            self.status_label.configure(text="Error: Selected path is not a folder.", text_color="#AF2324")
            return
        if s['mode'] == 'file' and not os.path.isfile(s['input']):
            self.status_label.configure(text="Error: Selected path is not a file.", text_color="#AF2324")
            return

        if not s.get('no_watermark', False) and not os.path.exists(s['wm']):
            self.status_label.configure(text="Error: Select Watermark Image.", text_color="#AF2324")
            return

        self.preview_btn.configure(state="disabled")
        self.process_btn.configure(state="disabled")
        self.status_label.configure(text="Processing...", text_color="#DCE4EE")
        self.progress_bar.set(0)
        
        thread = threading.Thread(target=self._run_process, args=(s,))
        thread.start()

    def _create_watermarked_image(self, pdf_path, page_num, s, temp_wm_path):
        no_wm = s.get('no_watermark', False)
        wm_img = None

        if not no_wm and s.get('wm') and os.path.exists(s['wm']):
            if s['wm'].lower().endswith(".svg"):
                if not os.path.exists(temp_wm_path):
                    from svglib.svglib import svg2rlg
                    from reportlab.graphics import renderPM
                    drawing = svg2rlg(s['wm'])
                    renderPM.drawToFile(drawing, temp_wm_path, bbox=(0, 0, 1000, 1000))
                wm_img = Image.open(temp_wm_path).convert("RGBA")
            else:
                wm_img = Image.open(s['wm']).convert("RGBA")

            if s['opacity'] < 100:
                alpha = wm_img.split()[3]
                alpha = ImageEnhance.Brightness(alpha).enhance(s['opacity'] / 100.0)
                wm_img.putalpha(alpha)
                
            if s['rotation'] != 0:
                wm_img = wm_img.rotate(s['rotation'], expand=True, resample=Image.Resampling.BICUBIC)

        is_pdf = pdf_path.lower().endswith('.pdf')
        if is_pdf:
            import fitz
            doc = fitz.open(pdf_path)
            page = doc.load_page(page_num)
            zoom = 2.0
            mat = fitz.Matrix(zoom, zoom)
            pix = page.get_pixmap(matrix=mat)
            img = Image.open(io.BytesIO(pix.tobytes("jpg"))).convert("RGB")
            doc.close()
        else:
            img = Image.open(pdf_path).convert("RGB")

        if self.erase_rect:
            ex, ey, ew, eh = self.erase_rect
            if ew > 0 and eh > 0:
                import cv2
                import numpy as np
                cv_img = np.array(img)
                cv_img = cv_img[:, :, ::-1].copy()
                
                mask = np.zeros(cv_img.shape[:2], dtype=np.uint8)
                mask[ey:ey+eh, ex:ex+ew] = 255
                
                inpainted = cv2.inpaint(cv_img, mask, 5, cv2.INPAINT_TELEA)
                inpainted = inpainted[:, :, ::-1]
                img = Image.fromarray(inpainted)
        
        img = img.convert("RGBA")

        orig_w, orig_h = img.size
        if s.get('keep_original_size', False):
            final_w = orig_w
            final_h = orig_h
        elif s['keep_aspect']:
            w_percent = (s['out_w'] / float(orig_w)) if orig_w > 0 else 1.0
            final_h = int(float(orig_h) * w_percent)
            final_w = s['out_w']
        else:
            final_w = s['out_w']
            final_h = s['out_h']
            
        img = img.resize((final_w, final_h), Image.Resampling.LANCZOS)
        img_w, img_h = img.size

        if not no_wm and wm_img is not None:
            wm_scale = (int(img_w * (s['size'] / 100.0))) / wm_img.size[0]
            new_wm_size = (int(wm_img.size[0] * wm_scale), int(wm_img.size[1] * wm_scale))
            if new_wm_size[0] > 0 and new_wm_size[1] > 0:
                wm_img = wm_img.resize(new_wm_size, Image.Resampling.LANCZOS)
                wm_w, wm_h = wm_img.size
                
                overlay = Image.new("RGBA", img.size, (255, 255, 255, 0))

                if s['repeat']:
                    spacing_x = int(wm_w * 0.5)
                    spacing_y = int(wm_h * 0.5)
                    
                    for y in range(-wm_h, img_h + wm_h, wm_h + spacing_y):
                        for x in range(-wm_w, img_w + wm_w, wm_w + spacing_x):
                            offset = (wm_w // 2) if (y // (wm_h + spacing_y)) % 2 != 0 else 0
                            overlay.paste(wm_img, (x + offset, y), wm_img)
                else:
                    paste_x, paste_y = 0, 0
                    
                    if "left" in s['position']: paste_x = s['inset']
                    elif "right" in s['position']: paste_x = img_w - wm_w - s['inset']
                    else: paste_x = (img_w - wm_w) // 2
                        
                    if "top" in s['position']: paste_y = s['inset']
                    elif "bottom" in s['position']: paste_y = img_h - wm_h - s['inset']
                    else: paste_y = (img_h - wm_h) // 2

                    paste_x = max(0, min(paste_x, img_w - wm_w))
                    paste_y = max(0, min(paste_y, img_h - wm_h))
                    overlay.paste(wm_img, (paste_x, paste_y), wm_img)

                img = Image.alpha_composite(img, overlay)

        return img.convert("RGB")

    def _run_process(self, s):
        out_dir = Path(s['out_dir'])
        os.makedirs(out_dir, exist_ok=True)
        temp_wm = "temp_wm.png"
        
        try:
            pdfs = []
            valid_exts = (".pdf", ".png", ".jpg", ".jpeg", ".webp", ".tiff", ".tif")
            if s['mode'] == 'file':
                pdfs = [s['input']]
            else:
                pdfs = [os.path.join(s['input'], f) for f in os.listdir(s['input']) if f.lower().endswith(valid_exts) and not f.startswith(".")]
                
            total_pdfs = len(pdfs)
            if total_pdfs == 0:
                self.update_status("Error: No valid files found.", "#AF2324")
                return
                
            processed_count = 0
            
            for pdf_idx, pdf_path in enumerate(pdfs):
                try:
                    is_pdf = pdf_path.lower().endswith('.pdf')
                    if is_pdf:
                        import fitz
                        doc = fitz.open(pdf_path)
                        total_pages = len(doc)
                        pages_to_process = parse_page_ranges(s['pages'], total_pages)
                        doc.close()
                    else:
                        pages_to_process = [0]
                    
                    pdf_name = Path(pdf_path).stem
                    
                    current_out_dir = out_dir
                    if s['mode'] == 'folder' and s.get('create_subfolders', False) and is_pdf:
                        current_out_dir = out_dir / pdf_name
                        os.makedirs(current_out_dir, exist_ok=True)
                    
                    pdf_images = []
                    for i, page_num in enumerate(pages_to_process):
                        self.update_status(f"Processing '{pdf_name}' - Page {page_num+1} ({i+1}/{len(pages_to_process)})")
                        
                        img = self._create_watermarked_image(pdf_path, page_num, s, temp_wm)
                        if s.get('combine_pdf'):
                            pdf_images.append(img.copy())
                        
                        ext = s['fmt'].lower()
                        if ext == "jpeg": ext = "jpg"
                        
                        filename = f"p{page_num + 1}_{pdf_name}.{ext}"
                        if s['extract_title'] and is_pdf:
                            title = self._extract_title_from_page(pdf_path, page_num)
                            if title:
                                if len(pages_to_process) > 1:
                                    filename = f"p{page_num + 1}_{title}.{ext}"
                                else:
                                    filename = f"{title}.{ext}"
                        elif not is_pdf:
                            filename = f"{pdf_name}.{ext}"

                        out_file = current_out_dir / filename
                        
                        if s['fmt'] == "PNG":
                            img.save(out_file, "PNG")
                        else:
                            format_val = "JPEG" if s['fmt'] == "JPEG" else "WEBP"
                            if s.get('keep_original_size', False):
                                img.save(out_file, format_val, quality=s.get('image_quality', 95))
                            else:
                                quality = 95
                                while quality > 10:
                                    img.save(out_file, format_val, quality=quality)
                                    if os.path.getsize(out_file) < s['target_kb'] * 1024:
                                        break
                                    quality -= 10
                                
                        processed_count += 1
                        
                        if s['mode'] == 'file':
                            self.after(0, self.progress_bar.set, (i+1)/len(pages_to_process))
                        else:
                            overall_prog = (pdf_idx / total_pdfs) + ((i+1)/len(pages_to_process) * (1/total_pdfs))
                            self.after(0, self.progress_bar.set, overall_prog)
                    
                    if s.get('combine_pdf') and pdf_images:
                        self.update_status(f"Saving combined PDF for '{pdf_name}'...")
                        pdf_out = current_out_dir / f"{pdf_name}_watermark.pdf"
                        rgb_images = [im.convert('RGB') for im in pdf_images]
                        if len(rgb_images) > 1:
                            rgb_images[0].save(pdf_out, save_all=True, append_images=rgb_images[1:])
                        else:
                            rgb_images[0].save(pdf_out)
                            
                except Exception as file_error:
                    import traceback
                    import time
                    err_msg = f"Error processing file '{pdf_path}':\n" + traceback.format_exc()
                    self.log_app_error(err_msg)
                    self.update_status(f"Skipped {Path(pdf_path).name} (Error saved to log)", "#AF2324")
                    time.sleep(1.5)

            self.update_status(f"Done! {processed_count} images saved.", "#28A745")
            
        except Exception as e:
            import traceback
            self.update_status("Processing Error", "#AF2324")
            self.log_app_error("Global processing error:\n" + traceback.format_exc())
            print(e)
        finally:
            if os.path.exists(temp_wm):
                try: os.remove(temp_wm)
                except: pass
            self.after(0, lambda: self.preview_btn.configure(state="normal"))
            self.after(0, lambda: self.process_btn.configure(state="normal"))

    def update_status(self, text, color="#DCE4EE"):
        status_text = text
        if text and not text.startswith("● "):
            status_text = f"● {text}"
        self.after(0, lambda: self.status_label.configure(text=status_text, text_color=color))

    def _extract_title_from_page(self, pdf_path, page_num):
        import fitz
        doc = fitz.open(pdf_path)
        page = doc.load_page(page_num)
        
        def clean_filename(name):
            try:
                from unidecode import unidecode
                name = unidecode(name)
            except ImportError:
                pass
            name = re.sub(r'[^\w\s-]', '', name)
            name = re.sub(r'\s+', ' ', name).strip()
            if len(name) > 50:
                name = name[:50].strip()
            return name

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
            
        mat = fitz.Matrix(2.0, 2.0)
        pix = page.get_pixmap(matrix=mat)
        img = Image.open(io.BytesIO(pix.tobytes("jpg"))).convert("RGB")
        doc.close()
        
        try:
            import pytesseract
            if platform.system() == 'Darwin' and not getattr(self, '_tesseract_configured', False):
                for t_path in ['/opt/homebrew/bin/tesseract', '/usr/local/bin/tesseract']:
                    if os.path.exists(t_path):
                        pytesseract.pytesseract.tesseract_cmd = t_path
                        break
                self._tesseract_configured = True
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
                
            line_avg_heights = []
            max_height = -1
            
            for line_id in line_heights:
                avg_h = sum(line_heights[line_id]) / len(line_heights[line_id])
                line_avg_heights.append((avg_h, " ".join(line_texts[line_id])))
                if avg_h > max_height:
                    max_height = avg_h
                    
            best_ocr_text_parts = []
            for avg_h, text in line_avg_heights:
                if avg_h >= max_height * 0.7:
                    best_ocr_text_parts.append(text)
                    
            best_ocr_text = " ".join(best_ocr_text_parts)
            
            if best_ocr_text:
                return clean_filename(best_ocr_text)
                
        except Exception as e:
            pass
            
        return ""

if __name__ == "__main__":
    app = PDFWatermarkApp()
    app.mainloop()
