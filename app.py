from __future__ import annotations

import os
import json
import csv
import traceback
from pathlib import Path
from typing import Dict, List, Tuple, Optional, Callable
import functools

# ----------------------------------------------------------------------
# Import seguro do Tkinter e Pillow, com mensagens amigáveis ao usuário
# ----------------------------------------------------------------------
try:
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
except Exception:
    print("Falha ao carregar Tkinter. Verifique sua instalação do Python.")
    raise

try:
    from PIL import Image, ImageDraw, ImageFont, ImageEnhance, ImageTk
except Exception:
    # Mostra alerta amigável e encerra cedo caso Pillow não esteja instalado
    root = tk.Tk()
    root.withdraw()
    messagebox.showerror(
        "Dependência ausente",
        "O pacote 'Pillow' não está instalado.\n\n"
        "Instale com:\n\n    pip install pillow"
    )
    raise

APP_NAME = "Marca d'Água — GUI"
DEFAULT_SETTINGS_FILE = "settings.json"
DEFAULT_LOG_FILE = "process_log.csv"

SUPPORTED_IMG_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


# ----------------------------------------------------------------------
# Utilitários de erro e logging
# ----------------------------------------------------------------------
def safe_ui_action(fn: Callable) -> Callable:
    """
    Decorador para handlers de UI: captura exceções, mostra messagebox
    e evita travamentos silenciosos.
    """
    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        try:
            return fn(self, *args, **kwargs)
        except Exception as exc:
            # Tenta gravar no log se existir contexto de saída
            try:
                with open(DEFAULT_LOG_FILE, "a", newline="", encoding="utf-8") as f:
                    writer = csv.writer(f)
                    writer.writerow(["internal", "error", "", f"{type(exc).__name__}: {exc}"])
                    # registra stack no log (última linha para não poluir)
                    tb = traceback.format_exc().strip().splitlines()[-1]
                    writer.writerow(["trace", "error", "", tb])
            except Exception:
                pass
            try:
                messagebox.showerror(APP_NAME, f"Ocorreu um erro:\n\n{type(exc).__name__}: {exc}")
            except Exception:
                print("ERRO:", f"{type(exc).__name__}: {exc}")
    return wrapper


def show_warning(msg: str) -> None:
    try:
        messagebox.showwarning(APP_NAME, msg)
    except Exception:
        print("AVISO:", msg)


def show_info(msg: str) -> None:
    try:
        messagebox.showinfo(APP_NAME, msg)
    except Exception:
        print("INFO:", msg)


# ----------------------------------------------------------------------
# Configurações (carregar/salvar/validar)
# ----------------------------------------------------------------------
def load_settings(path: str = DEFAULT_SETTINGS_FILE) -> Dict:
    defaults = {
        "watermark_mode": "text",
        "watermark_text": "SAMPLE",
        "watermark_image": "",
        "position": "bottom_right",
        "opacity": 40,
        "scale_pct": 20,
        "rotation": 0,
        "margin": 16,
        "last_input_dir": str(Path.home()),
        "last_output_dir": str(Path.home() / "output"),
        "font_path": "",
    }
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            defaults.update(data)
        except Exception:
            # Falha silenciosa: mantém defaults e segue
            pass
    return defaults


def save_settings(settings: Dict, path: str = DEFAULT_SETTINGS_FILE) -> None:
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(settings, f, ensure_ascii=False, indent=2)
    except Exception as e:
        show_warning(f"Não foi possível salvar as configurações:\n{e}")


def validate_settings(settings: Dict, file_list: Optional[List[str]] = None, out_dir: Optional[str] = None) -> List[str]:
    errors = []

    mode = settings.get("watermark_mode")
    if mode not in {"text", "image"}:
        errors.append("Modo de marca d'água inválido (use 'text' ou 'image').")

    if mode == "text":
        text = (settings.get("watermark_text") or "").strip()
        if not text:
            errors.append("Informe o texto da marca d'água (modo Texto).")
        if len(text) > 200:
            errors.append("Texto da marca d'água muito longo (máx. 200 caracteres).")

    if mode == "image":
        wm_img = settings.get("watermark_image") or ""
        if not wm_img or not os.path.exists(wm_img):
            errors.append("Informe um arquivo de logo existente (modo Imagem).")
        else:
            if Path(wm_img).suffix.lower() not in SUPPORTED_IMG_EXT:
                errors.append("Logo deve ser PNG/JPG/JPEG/WebP/BMP.")

    if settings.get("position") not in {"top_left", "top_right", "center", "bottom_left", "bottom_right"}:
        errors.append("Posição inválida.")

    # Campos numéricos com faixas
    def _as_int(name: str, lo: int, hi: int, friendly: str) -> Optional[int]:
        try:
            v = int(settings.get(name))
            if v < lo or v > hi:
                errors.append(f"{friendly} deve estar entre {lo} e {hi}.")
                return None
            return v
        except Exception:
            errors.append(f"{friendly} deve ser número inteiro ({lo}–{hi}).")
            return None

    _as_int("opacity", 0, 100, "Opacidade")
    _as_int("scale_pct", 1, 100, "Escala (%)")
    _as_int("rotation", -180, 180, "Rotação (°)")
    try:
        mg = int(settings.get("margin", 16))
        if mg < 0:
            errors.append("Margem não pode ser negativa.")
    except Exception:
        errors.append("Margem deve ser número inteiro (≥ 0).")

    # Fonte opcional
    font_path = (settings.get("font_path") or "").strip()
    if font_path:
        if not os.path.exists(font_path):
            errors.append("O caminho da fonte TTF não existe.")
        elif Path(font_path).suffix.lower() != ".ttf":
            errors.append("A fonte deve ser um arquivo .ttf.")

    # Lista de arquivos (quando fornecida)
    if file_list is not None:
        if not file_list:
            errors.append("Selecione ao menos uma imagem para processar.")
        else:
            invalids = [p for p in file_list if not os.path.exists(p)]
            if invalids:
                msg = ", ".join(invalids[:3]) + ("..." if len(invalids) > 3 else "")
                errors.append(f"Arquivos inexistentes: {msg}")
            bad_ext = [p for p in file_list if Path(p).suffix.lower() not in SUPPORTED_IMG_EXT]
            if bad_ext:
                errors.append("Há arquivos com extensão não suportada na seleção.")

    # Pasta de saída (quando fornecida)
    if out_dir is not None:
        if not out_dir.strip():
            errors.append("Defina a pasta de saída.")
        else:
            try:
                os.makedirs(out_dir, exist_ok=True)
                test_file = Path(out_dir) / ".writetest"
                with open(test_file, "w", encoding="utf-8") as f:
                    f.write("ok")
                try:
                    test_file.unlink(missing_ok=True)  # Python 3.8+
                except TypeError:
                    test_file.unlink()
            except Exception:
                errors.append("Sem permissão para escrever na pasta de saída.")

    return errors


# ----------------------------------------------------------------------
# Funções de imagem
# ----------------------------------------------------------------------
def _compute_position(img_size: Tuple[int, int], wm_size: Tuple[int, int], pos: str, margin: int = 16) -> Tuple[int, int]:
    W, H = img_size
    w, h = wm_size
    positions = {
        "top_left": (margin, margin),
        "top_right": (W - w - margin, margin),
        "center": ((W - w) // 2, (H - h) // 2),
        "bottom_left": (margin, H - h - margin),
        "bottom_right": (W - w - margin, H - h - margin),
    }
    return positions.get(pos, positions["bottom_right"])


def _apply_opacity(img: Image.Image, opacity: float) -> Image.Image:
    if img.mode != "RGBA":
        img = img.convert("RGBA")
    alpha = img.split()[3]
    enhancer = ImageEnhance.Brightness(alpha)
    alpha = enhancer.enhance(max(0.0, min(1.0, opacity)))
    img.putalpha(alpha)
    return img


def apply_watermark_text(
    image_path: str,
    output_path: str,
    text: str,
    position: str = "bottom_right",
    opacity_pct: int = 40,
    scale_pct: int = 20,
    rotation: int = 0,
    margin: int = 16,
    font_path: Optional[str] = None,
) -> None:
    base = Image.open(image_path).convert("RGBA")
    W, _ = base.size

    approx_font_size = max(10, int(W * (scale_pct / 100)))
    try:
        if font_path and os.path.exists(font_path):
            font = ImageFont.truetype(font_path, approx_font_size)
        else:
            font = ImageFont.load_default()
    except Exception:
        font = ImageFont.load_default()

    text_layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(text_layer)

    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]

    text_img = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    d2 = ImageDraw.Draw(text_img)
    d2.text((0, 0), text, fill=(255, 255, 255, 255), font=font)

    if rotation:
        text_img = text_img.rotate(rotation, expand=True)
        tw, th = text_img.size

    opacity = max(0.0, min(1.0, opacity_pct / 100.0))
    text_img = _apply_opacity(text_img, opacity)

    x, y = _compute_position(base.size, (tw, th), position, margin)
    text_layer.paste(text_img, (x, y), text_img)

    result = Image.alpha_composite(base, text_layer)
    _save_image_with_suffix(result, image_path, output_path)


def apply_watermark_image(
    image_path: str,
    output_path: str,
    watermark_path: str,
    position: str = "bottom_right",
    opacity_pct: int = 40,
    scale_pct: int = 20,
    rotation: int = 0,
    margin: int = 16,
) -> None:
    base = Image.open(image_path).convert("RGBA")
    W, _ = base.size

    wm = Image.open(watermark_path).convert("RGBA")
    # redimensiona proporcionalmente pela largura alvo
    target_w = max(1, int(W * (scale_pct / 100)))
    ratio = target_w / max(1, wm.size[0])
    new_size = (target_w, max(1, int(wm.size[1] * ratio)))
    wm = wm.resize(new_size, Image.LANCZOS)

    if rotation:
        wm = wm.rotate(rotation, expand=True)

    opacity = max(0.0, min(1.0, opacity_pct / 100.0))
    wm = _apply_opacity(wm, opacity)

    x, y = _compute_position(base.size, wm.size, position, margin)

    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    layer.paste(wm, (x, y), wm)
    result = Image.alpha_composite(base, layer)

    _save_image_with_suffix(result, image_path, output_path)


def _save_image_with_suffix(img_rgba: Image.Image, src_path: str, out_dir: str) -> None:
    out_dir = str(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    src = Path(src_path)
    stem, ext = src.stem, src.suffix.lower()
    # preserva extensão comum; caso contrário, salva como PNG
    out_name = f"{stem}_wm{ext if ext in ('.png', '.jpg', '.jpeg', '.webp') else '.png'}"
    out_path = Path(out_dir) / out_name

    try:
        if out_path.suffix.lower() in (".jpg", ".jpeg"):
            img_rgb = img_rgba.convert("RGB")
            img_rgb.save(out_path, quality=92, optimize=True)
        else:
            img_rgba.save(out_path)
    except PermissionError as e:
        raise PermissionError("Sem permissão para gravar arquivo na pasta de saída.") from e
    except OSError as e:
        raise OSError("Falha ao salvar a imagem processada (disco cheio? caminho inválido?).") from e


def process_batch(file_paths: List[str], settings: Dict, output_dir: str, log_file: str = DEFAULT_LOG_FILE) -> None:
    os.makedirs(output_dir, exist_ok=True)
    log_exists = os.path.exists(log_file)

    with open(log_file, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not log_exists:
            writer.writerow(["filename", "status", "output_path", "error"])
        for p in file_paths:
            try:
                if settings["watermark_mode"] == "text":
                    apply_watermark_text(
                        image_path=p,
                        output_path=output_dir,
                        text=settings.get("watermark_text", "SAMPLE"),
                        position=settings.get("position", "bottom_right"),
                        opacity_pct=int(settings.get("opacity", 40)),
                        scale_pct=int(settings.get("scale_pct", 20)),
                        rotation=int(settings.get("rotation", 0)),
                        margin=int(settings.get("margin", 16)),
                        font_path=settings.get("font_path") or None,
                    )
                else:
                    wm_img = settings.get("watermark_image", "")
                    if not wm_img or not os.path.exists(wm_img):
                        raise FileNotFoundError("A logo da marca d’água não foi informada (ou arquivo não existe).")
                    apply_watermark_image(
                        image_path=p,
                        output_path=output_dir,
                        watermark_path=wm_img,
                        position=settings.get("position", "bottom_right"),
                        opacity_pct=int(settings.get("opacity", 40)),
                        scale_pct=int(settings.get("scale_pct", 20)),
                        rotation=int(settings.get("rotation", 0)),
                        margin=int(settings.get("margin", 16)),
                    )
                writer.writerow([p, "ok", str(Path(output_dir) / (Path(p).stem + "_wm" + Path(p).suffix)), ""])
            except MemoryError:
                writer.writerow([p, "error", "", "Memória insuficiente para processar esta imagem. Feche outros apps e tente novamente."])
            except FileNotFoundError as e:
                writer.writerow([p, "error", "", str(e)])
            except Exception as e:
                writer.writerow([p, "error", "", f"{type(e).__name__}: {e}"])


# ----------------------------------------------------------------------
# Aplicação Tkinter (com handlers protegidos por safe_ui_action)
# ----------------------------------------------------------------------
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_NAME)
        self.geometry("900x560")
        self.resizable(True, True)

        self.settings: Dict = load_settings()
        self.file_list: List[str] = []

        self._build_ui()

    def _build_ui(self):
        files_frame = ttk.LabelFrame(self, text="Arquivos")
        files_frame.pack(fill="x", padx=12, pady=8)

        self.in_files_var = tk.StringVar(value="Nenhum arquivo selecionado")
        ttk.Button(files_frame, text="Selecionar imagens...", command=self.on_pick_files).pack(side="left", padx=8, pady=8)
        ttk.Label(files_frame, textvariable=self.in_files_var).pack(side="left", padx=8)

        ttk.Button(files_frame, text="Definir pasta de saída...", command=self.on_pick_output).pack(side="left", padx=8)
        self.out_dir_var = tk.StringVar(value=self.settings.get("last_output_dir", ""))
        ttk.Entry(files_frame, textvariable=self.out_dir_var, width=50).pack(side="left", padx=8)

        opts = ttk.LabelFrame(self, text="Opções de marca d'água")
        opts.pack(fill="x", padx=12, pady=8)

        self.wm_mode = tk.StringVar(value=self.settings.get("watermark_mode", "text"))
        ttk.Radiobutton(opts, text="Texto", value="text", variable=self.wm_mode, command=self._refresh_mode).grid(row=0, column=0, padx=8, pady=6, sticky="w")
        ttk.Radiobutton(opts, text="Imagem", value="image", variable=self.wm_mode, command=self._refresh_mode).grid(row=0, column=1, padx=8, pady=6, sticky="w")

        ttk.Label(opts, text="Texto:").grid(row=1, column=0, sticky="e", padx=8)
        self.text_var = tk.StringVar(value=self.settings.get("watermark_text", "SAMPLE"))
        self.text_entry = ttk.Entry(opts, textvariable=self.text_var, width=40)
        self.text_entry.grid(row=1, column=1, columnspan=3, sticky="w", padx=8)

        ttk.Label(opts, text="Logo (PNG/JPG/…):").grid(row=2, column=0, sticky="e", padx=8)
        self.wm_img_var = tk.StringVar(value=self.settings.get("watermark_image", ""))
        ttk.Entry(opts, textvariable=self.wm_img_var, width=40).grid(row=2, column=1, sticky="w", padx=8)
        ttk.Button(opts, text="Escolher...", command=self.on_pick_wm_image).grid(row=2, column=2, sticky="w", padx=4)

        ttk.Label(opts, text="Fonte TTF (opcional):").grid(row=3, column=0, sticky="e", padx=8)
        self.font_var = tk.StringVar(value=self.settings.get("font_path", ""))
        ttk.Entry(opts, textvariable=self.font_var, width=40).grid(row=3, column=1, sticky="w", padx=8)
        ttk.Button(opts, text="Escolher...", command=self.on_pick_font).grid(row=3, column=2, sticky="w", padx=4)

        ttk.Label(opts, text="Posição:").grid(row=4, column=0, sticky="e", padx=8)
        self.pos_var = tk.StringVar(value=self.settings.get("position", "bottom_right"))
        self.pos_cb = ttk.Combobox(
            opts,
            textvariable=self.pos_var,
            values=["top_left", "top_right", "center", "bottom_left", "bottom_right"],
            width=17,
            state="readonly",
        )
        self.pos_cb.grid(row=4, column=1, sticky="w", padx=8)

        ttk.Label(opts, text="Opacidade (%):").grid(row=4, column=2, sticky="e")
        self.opacity_var = tk.IntVar(value=int(self.settings.get("opacity", 40)))
        ttk.Spinbox(opts, from_=0, to=100, increment=1, textvariable=self.opacity_var, width=6).grid(row=4, column=3, sticky="w", padx=8)

        ttk.Label(opts, text="Escala (% largura):").grid(row=5, column=0, sticky="e", padx=8)
        self.scale_var = tk.IntVar(value=int(self.settings.get("scale_pct", 20)))
        ttk.Spinbox(opts, from_=1, to=100, increment=1, textvariable=self.scale_var, width=6).grid(row=5, column=1, sticky="w", padx=8)

        ttk.Label(opts, text="Rotação (°):").grid(row=5, column=2, sticky="e")
        self.rot_var = tk.IntVar(value=int(self.settings.get("rotation", 0)))
        ttk.Spinbox(opts, from_=-180, to=180, increment=1, textvariable=self.rot_var, width=6).grid(row=5, column=3, sticky="w", padx=8)

        ttk.Label(opts, text="Margem (px):").grid(row=6, column=0, sticky="e", padx=8)
        self.margin_var = tk.IntVar(value=int(self.settings.get("margin", 16)))
        ttk.Spinbox(opts, from_=0, to=200, increment=1, textvariable=self.margin_var, width=6).grid(row=6, column=1, sticky="w", padx=8)

        actions = ttk.Frame(self)
        actions.pack(fill="x", padx=12, pady=8)
        ttk.Button(actions, text="Salvar Ajustes", command=self.on_save_settings).pack(side="left", padx=6)
        ttk.Button(actions, text="Pré-visualizar 1ª imagem", command=self.on_preview_one).pack(side="left", padx=6)
        ttk.Button(actions, text="Processar Lote", command=self.on_process_batch).pack(side="left", padx=6)

        prev_frame = ttk.LabelFrame(self, text="Pré-visualização")
        prev_frame.pack(fill="both", expand=True, padx=12, pady=8)
        self.preview = tk.Label(prev_frame, anchor="center")
        self.preview.pack(fill="both", expand=True)

        self._refresh_mode()

    # ---------------- Handlers (com @safe_ui_action) ----------------
    @safe_ui_action
    def on_pick_files(self):
        paths = filedialog.askopenfilenames(
            title="Selecione imagens",
            filetypes=[("Imagens", ".png;.jpg;.jpeg;.webp;.bmp"), ("Todos", ".*")],
            initialdir=self.settings.get("last_input_dir", str(Path.home()))
        )
        if paths:
            valid = [p for p in paths if Path(p).suffix.lower() in SUPPORTED_IMG_EXT]
            skipped = len(paths) - len(valid)
            self.file_list = list(valid)
            self.in_files_var.set(f"{len(self.file_list)} arquivo(s) selecionado(s)")
            if self.file_list:
                self.settings["last_input_dir"] = str(Path(self.file_list[0]).parent)
            if skipped:
                show_warning(f"{skipped} arquivo(s) ignorado(s) por extensão não suportada.")

    @safe_ui_action
    def on_pick_output(self):
        out_dir = filedialog.askdirectory(title="Escolha a pasta de saída", initialdir=self.out_dir_var.get())
        if out_dir:
            self.out_dir_var.set(out_dir)

    @safe_ui_action
    def on_pick_wm_image(self):
        p = filedialog.askopenfilename(
            title="Escolha a imagem de marca d'água",
            filetypes=[("Imagens", ".png;.jpg;.jpeg;.webp;.bmp"), ("Todos", ".*")],
            initialdir=self.settings.get("last_input_dir", str(Path.home()))
        )
        if p:
            if Path(p).suffix.lower() not in SUPPORTED_IMG_EXT:
                show_warning("Extensão não suportada para a logo. Use PNG/JPG/JPEG/WebP/BMP.")
                return
            self.wm_img_var.set(p)

    @safe_ui_action
    def on_pick_font(self):
        p = filedialog.askopenfilename(
            title="Escolha a fonte TTF",
            filetypes=[("Fontes TrueType", ".ttf"), ("Todos", ".*")],
            initialdir=str(Path.home())
        )
        if p:
            if Path(p).suffix.lower() != ".ttf":
                show_warning("Selecione um arquivo .ttf válido.")
                return
            self.font_var.set(p)

    @safe_ui_action
    def on_save_settings(self):
        self._pull_settings_from_ui()
        errs = validate_settings(self.settings)
        if errs:
            messagebox.showerror(APP_NAME, "Erros de validação:\n- " + "\n- ".join(errs))
            return
        save_settings(self.settings)
        show_info("Ajustes salvos em settings.json")

    @safe_ui_action
    def on_preview_one(self):
        if not self.file_list:
            show_warning("Selecione pelo menos uma imagem para pré-visualizar.")
            return

        s = self._collect_current_settings()
        errs = validate_settings(s)
        if errs:
            messagebox.showerror(APP_NAME, "Erros de validação:\n- " + "\n- ".join(errs))
            return

        first = self.file_list[0]
        if not os.path.exists(first):
            messagebox.showerror(APP_NAME, "O primeiro arquivo selecionado não existe.")
            return

        tmp_out = Path(Path(first).parent) / "preview_output"
        os.makedirs(tmp_out, exist_ok=True)

        # Tenta processar e mostrar
        if s["watermark_mode"] == "text":
            apply_watermark_text(
                image_path=first,
                output_path=str(tmp_out),
                text=s["watermark_text"],
                position=s["position"],
                opacity_pct=int(s["opacity"]),
                scale_pct=int(s["scale_pct"]),
                rotation=int(s["rotation"]),
                margin=int(s["margin"]),
                font_path=s.get("font_path") or None,
            )
        else:
            apply_watermark_image(
                image_path=first,
                output_path=str(tmp_out),
                watermark_path=s["watermark_image"],
                position=s["position"],
                opacity_pct=int(s["opacity"]),
                scale_pct=int(s["scale_pct"]),
                rotation=int(s["rotation"]),
                margin=int(s["margin"]),
            )

        out_name = Path(first).stem + "_wm" + Path(first).suffix
        out_path = Path(tmp_out) / out_name
        if not out_path.exists():
            raise FileNotFoundError("Falha ao gerar a pré-visualização (arquivo de saída não encontrado).")

        im = Image.open(out_path)
        # Ajusta ao tamanho atual do widget
        w = self.preview.winfo_width() or 600
        h = self.preview.winfo_height() or 360
        im.thumbnail((w, h))
        self.tk_prev = ImageTk.PhotoImage(im)
        self.preview.configure(image=self.tk_prev)

    @safe_ui_action
    def on_process_batch(self):
        if not self.file_list:
            show_warning("Selecione imagens para processar.")
            return

        out_dir = self.out_dir_var.get().strip()
        s = self._collect_current_settings()

        errs = validate_settings(s, file_list=self.file_list, out_dir=out_dir)
        if errs:
            messagebox.showerror(APP_NAME, "Erros de validação:\n- " + "\n- ".join(errs))
            return

        save_settings(s)  # persiste antes de processar

        process_batch(self.file_list, s, out_dir, DEFAULT_LOG_FILE)
        show_info(f"Processamento finalizado.\nSaída: {out_dir}\nLog: {DEFAULT_LOG_FILE}")

    # ---------------- Helpers ----------------
    def _pull_settings_from_ui(self):
        self.settings.update({
            "watermark_mode": self.wm_mode.get(),
            "watermark_text": self.text_var.get(),
            "watermark_image": self.wm_img_var.get(),
            "position": self.pos_var.get(),
            "opacity": int(self.opacity_var.get()),
            "scale_pct": int(self.scale_var.get()),
            "rotation": int(self.rot_var.get()),
            "margin": int(self.margin_var.get()),
            "last_output_dir": self.out_dir_var.get(),
            "font_path": self.font_var.get(),
        })

    def _collect_current_settings(self) -> Dict:
        return {
            "watermark_mode": self.wm_mode.get(),
            "watermark_text": self.text_var.get(),
            "watermark_image": self.wm_img_var.get(),
            "position": self.pos_var.get(),
            "opacity": int(self.opacity_var.get()),
            "scale_pct": int(self.scale_var.get()),
            "rotation": int(self.rot_var.get()),
            "margin": int(self.margin_var.get()),
            "last_output_dir": self.out_dir_var.get(),
            "font_path": self.font_var.get(),
        }

    def _refresh_mode(self):
        is_text = self.wm_mode.get() == "text"
        state_text = "normal" if is_text else "disabled"
        self.text_entry.configure(state=state_text)


# ----------------------------------------------------------------------
# Ponto de entrada
# ----------------------------------------------------------------------
if __name__ == "__main__":
    try:
        app = App()
        app.mainloop()
    except Exception as e:
        try:
            messagebox.showerror(APP_NAME, f"Erro fatal:\n{type(e).__name__}: {e}")
        except Exception:
            print("Erro fatal:", e)
        raise
