import fitz
from PIL import Image
import io
import os
from pathlib import Path
from svglib import svg2rlg
from reportlab.graphics import renderPM

def process():
    input_pdf = "/Users/lambev/projects/hermes pdf to image watermark/From_Object_to_Opportunity_(2).pdf"
    watermark_svg = "/Users/lambev/projects/hermes pdf to image watermark/bih-logo-icon-vert-white.svg"
    output_dir = Path("/Users/lambev/projects/hermes pdf to image watermark/processed_outputs")
    
    if not os.path.exists(input_pdf):
        print(f"Error: {input_pdf} not found")
        return
    if not os.path.exists(watermark_svg):
        print(f"Error: {watermark_svg} not found")
        return
    
    os.makedirs(output_dir, exist_ok=True)
    
    # Prepare watermark
    drawing = svg2rlg(watermark_svg)
    temp_wm_path = "temp_wm.png"
    renderPM.drawToFile(drawing, filename=temp_wm_path, bbox=(0, 0, 1000, 1000))
    wm_img = Image.open(temp_wm_path).convert("RGBA")

    doc = fitz.open(input_pdf)
    print(f"Processing {len(doc)} pages...")
    
    for page_num in range(len(doc)):
        page = doc.load_page(page_num)
        zoom = 2.0
        mat = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=mat)
        img = Image.open(io.BytesIO(pix.tobytes("jpg")))

        # Resize to 1920 width (maintain aspect ratio)
        orig_w, orig_h = img.size
        w_percent = (1920 / float(orig_w)) if orig_w > 0 else 1.0
        h_size = int(float(orig_h) * w_percent)
        img = img.resize((1920, h_size), Image.Resampling.LANCZOS)

        # Watermark - scale to 40% of width
        wm_scale = (int(1920 * 0.4)) / wm_img.size[0]
        new_wm_size = (int(wm_img.size[1] * wm_scale), int(wm_img.size[0] * wm_scale))
        resized_wm = wm_img.resize(new_wm_size, Image.Resampling.LANCZOS)

        # Center it
        paste_x = (img.size[0] - resized_wm.size[0]) // 2
        paste_y = (img.size[1] - resized_wm.size[1]) // 2
        img.paste(resized_wm, (paste_x, paste_y), resized_wm)

        # Save WebP
        filename = f"page_{page_num + 1}.webp"
        out_file = output_dir / filename
        
        quality = 90
        while quality > 10:
            img.save(out_file, "WEBP", quality=quality)
            if os.path.getsize(out_file) < 100 * 1024: # 100 KB
                break
            quality -= 10
            if os.path.exists(out_file):
                os.remove(out_file)

        print(f"Page {page_num+1} saved.")

    doc.close()
    if os.path.exists(temp_wm_path):
        os.remove(temp_wm_path)
    print(f"Done. Files are in: {output_dir}")

if __name__ == "__main__":
    process()
