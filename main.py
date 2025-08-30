import os
import time
import traceback
import fitz  # PyMuPDF
import pytesseract
from PIL import Image
from io import BytesIO
import threading

from kivy.lang import Builder
from kivy.core.window import Window
from kivy.graphics.texture import Texture
from kivy.uix.image import Image as KivyImage
from kivy.clock import Clock
from kivy.metrics import dp

from kivymd.app import MDApp
from kivymd.uix.filemanager import MDFileManager
from kivymd.uix.snackbar import Snackbar
from kivymd.uix.menu import MDDropdownMenu
from kivymd.uix.label import MDLabel
from kivymd.uix.spinner import MDSpinner

from deep_translator import GoogleTranslator

#đường dẫn tới Tesseract:
pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\\tesseract.exe"

KV = """
MDScreen:
    MDBoxLayout:
        orientation: "vertical"

        MDTopAppBar:
            title: "PDF Translator"
            elevation: 4
            left_action_items: [["file", lambda x: app.open_file_manager()]]
            right_action_items: [["translate", lambda x: app.translate_pdf()]]
            md_bg_color: app.theme_cls.primary_color

        MDBoxLayout:
            adaptive_height: True
            spacing: "10dp"
            padding: "10dp"

            MDLabel:
                text: "Ngôn ngữ:"
                size_hint_x: None
                width: "100dp"

            MDRaisedButton:
                id: lang_button
                text: app.current_lang
                on_release: app.menu.open()

        ScrollView:
            MDBoxLayout:
                id: pdf_box
                orientation: "vertical"
                adaptive_height: True
                padding: "10dp"
                spacing: "10dp"
"""

# --- Helpers ----------------
def log_exception(exc: Exception):
    s = traceback.format_exc()
    with open("translate_error.log", "a", encoding="utf-8") as f:
        f.write(f"{time.asctime()} - {s}\n")


def chunk_text(text: str, max_chars: int = 3000):
    if not text:
        return []
    parts = []
    lines = text.splitlines(keepends=True)
    cur = ""
    for ln in lines:
        if len(cur) + len(ln) <= max_chars:
            cur += ln
        else:
            parts.append(cur)
            cur = ln
    if cur:
        parts.append(cur)
    final = []
    for p in parts:
        if len(p) <= max_chars:
            final.append(p)
        else:
            for i in range(0, len(p), max_chars):
                final.append(p[i:i+max_chars])
    return final

# --- App --------------------
class PDFApp(MDApp):
    file_manager = None
    file_path = None
    current_lang = "EN → VI"
    lang_map = {
        "EN → VI": ("en", "vi"),
        "VI → EN": ("vi", "en"),
        "JA → VI": ("ja", "vi"),
        "FR → VI": ("fr", "vi"),
    }

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        Window.bind(on_keyboard=self.events)
        self.manager_open = False
        self.file_manager = MDFileManager(
            exit_manager=self.exit_manager, select_path=self.select_path
        )
        self.spinner = None  # giữ spinner

    def build(self):
        self.theme_cls.primary_palette = "Blue"
        self.root = Builder.load_string(KV)

        # Spinner overlay (ẩn ban đầu)
        self.spinner = MDSpinner(
            size_hint=(None, None),
            size=(dp(48), dp(48)),
            pos_hint={"center_x": 0.5, "center_y": 0.5},
            active=False,
            opacity=0
        )
        self.root.add_widget(self.spinner)

        menu_items = [
            {"text": k, "viewclass": "OneLineListItem", "on_release": lambda x=k: self.set_lang(x)}
            for k in self.lang_map.keys()
        ]
        self.menu = MDDropdownMenu(caller=self.root.ids.lang_button, items=menu_items, width_mult=4)
        return self.root

    def show_spinner(self, show=True):
        if self.spinner:
            self.spinner.active = show
            self.spinner.opacity = 1 if show else 0

    def set_lang(self, lang):
        self.current_lang = lang
        try:
            self.root.ids.lang_button.text = lang
        except Exception:
            pass
        self.menu.dismiss()

    def open_file_manager(self):
        self.file_manager.show(os.path.expanduser("~"))
        self.manager_open = True

    def exit_manager(self, *args):
        try:
            self.file_manager.close()
        except Exception:
            pass
        self.manager_open = False

    def select_path(self, path):
        self.exit_manager()
        if path and path.lower().endswith(".pdf"):
            self.file_path = path
            try:
                self.read_pdf(path)
                self._show_message(f"Đã mở: {os.path.basename(path)}")
            except Exception as e:
                log_exception(e)
                self._show_message(f"Lỗi khi mở PDF: {e}")
        else:
            self._show_message("Vui lòng chọn file PDF!")

    def read_pdf(self, path):
        box = self.root.ids.pdf_box
        box.clear_widgets()
        try:
            doc = fitz.open(path)
        except Exception as e:
            log_exception(e)
            raise

        for page_num, page in enumerate(doc, start=1):
            try:
                page_text = page.get_text("text") or ""
            except Exception:
                page_text = ""

            if page_text.strip():
                lbl = MDLabel(
                    text=f"📄 Trang {page_num}:\n{page_text.strip()}",
                    halign="left",
                    adaptive_height=True
                )
                box.add_widget(lbl)
            else:
                try:
                    pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
                    img_bytes = pix.tobytes("png")
                    pil_img = Image.open(BytesIO(img_bytes)).convert("RGBA")
                except Exception as e:
                    log_exception(e)
                    continue

                try:
                    ocr_text = pytesseract.image_to_string(pil_img, lang="eng")
                except Exception as e:
                    ocr_text = ""
                    log_exception(e)

                try:
                    texture = Texture.create(size=pil_img.size, colorfmt="rgba")
                    texture.blit_buffer(pil_img.tobytes(), colorfmt="rgba", bufferfmt="ubyte")
                    kivy_img = KivyImage(texture=texture, size_hint_y=None, allow_stretch=True)
                    kivy_img.height = dp(400)
                    box.add_widget(kivy_img)
                except Exception as e:
                    log_exception(e)

                lbl = MDLabel(
                    text=f"📄 Trang {page_num} (OCR):\n{ocr_text.strip()}",
                    halign="left",
                    adaptive_height=True
                )
                box.add_widget(lbl)

        if not box.children:
            box.add_widget(MDLabel(text="Không tìm thấy chữ/ảnh trong PDF.", adaptive_height=True))

    def translate_pdf(self):
        if not self.file_path:
            self._show_message("Chưa chọn file PDF!")
            return

        box = self.root.ids.pdf_box
        label_widgets = [w for w in box.children if isinstance(w, MDLabel)]
        if not label_widgets:
            self._show_message("Không có nội dung để dịch!")
            return

        prefixes, contents = [], []
        for lbl in label_widgets:
            orig = lbl.text or ""
            parts = orig.split(":\n", 1)
            if len(parts) == 2:
                prefixes.append(parts[0] + ":\n")
                contents.append(parts[1])
            else:
                prefixes.append("")
                contents.append(orig)

        def worker(contents_list, widgets_list, prefixes_list):
            src, dest = self.lang_map.get(self.current_lang, ("en", "vi"))
            translator = GoogleTranslator(source=src, target=dest)
            translated_list = []

            for txt in contents_list:
                if not txt or not txt.strip():
                    translated_list.append("")
                    continue

                parts = chunk_text(txt, max_chars=2500)
                translated_parts = []
                for part in parts:
                    success = False
                    for attempt in range(3):
                        try:
                            translated_part = translator.translate(part)
                            translated_parts.append(translated_part)
                            success = True
                            break
                        except Exception as ex:
                            log_exception(ex)
                            time.sleep(1 + attempt)
                    if not success:
                        translated_parts.append("[Lỗi dịch một đoạn]")
                translated_list.append("".join(translated_parts))

            for i, widget in enumerate(widgets_list):
                new_text = prefixes_list[i] + (translated_list[i] if i < len(translated_list) else "")
                Clock.schedule_once(lambda dt, w=widget, t=new_text: self.update_label(w, t))

            Clock.schedule_once(lambda dt: self.show_spinner(False))
            Clock.schedule_once(lambda dt: self._show_message("Dịch xong!"))

        self.show_spinner(True)
        threading.Thread(target=worker, args=(contents, label_widgets, prefixes), daemon=True).start()

    def update_label(self, child, new_text):
        try:
            child.text = new_text
        except Exception as e:
            log_exception(e)
            print("Lỗi update_label:", e)

    def events(self, instance, keyboard, keycode, text, modifiers):
        if keyboard in (27, 1001):
            if self.manager_open:
                self.exit_manager()
                return True
        return False

    def _show_message(self, message, duration=3):
        def _do(dt):
            try:
                from kivymd.uix.snackbar import MDSnackbar, MDSnackbarText
                MDSnackbar(MDSnackbarText(text=str(message)), y=dp(24), pos_hint={"center_x": 0.5}, duration=duration).open()
            except Exception:
                try:
                    Snackbar(text=str(message)).open()
                except Exception:
                    print("MSG:", message)
        Clock.schedule_once(_do)


if __name__ == "__main__":
    PDFApp().run()
