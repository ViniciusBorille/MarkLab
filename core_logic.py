# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import json
import csv
import traceback
import time
import queue # ### NOVO ###
import threading # ### NOVO ###
from pathlib import Path
from typing import Dict, List, Tuple, Optional, Callable

try:
    from PIL import Image, ImageDraw, ImageFont, ImageEnhance
except ImportError:
    print("FATAL: Biblioteca 'Pillow' não encontrada. Instale com: pip install pillow")
    raise

# ----------------------------------------------------------------------
# Constantes
# ----------------------------------------------------------------------
APP_NAME = "Marca d'Água — GUI"
DEFAULT_SETTINGS_FILE = "settings.json"
DEFAULT_LOG_FILE = "process_log.csv"
PRESETS_FILE = "presets.json" # ### NOVO ###

SUPPORTED_IMG_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}

# ----------------------------------------------------------------------
# Configurações (Settings)
# ----------------------------------------------------------------------

def load_settings(path: str = DEFAULT_SETTINGS_FILE) -> Dict:
    """Carrega as configurações do JSON, usando padrões se o arquivo falhar."""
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
        "theme": "dark",
    }
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            defaults.update(data)
        except Exception:
            pass
    return defaults


def save_settings(settings: Dict, path: str = DEFAULT_SETTINGS_FILE) -> bool:
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(settings, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False

# ----------------------------------------------------------------------
# Configurações (Presets)
# ----------------------------------------------------------------------

def load_presets(path: str = PRESETS_FILE) -> Dict[str, Dict]:
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                return data
            return {}
    except Exception:
        return {}


def save_presets(presets: Dict[str, Dict], path: str = PRESETS_FILE) -> bool:
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(presets, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False

# ----------------------------------------------------------------------
# Validação
# ----------------------------------------------------------------------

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

    font_path = (settings.get("font_path") or "").strip()
    if font_path:
        if not os.path.exists(font_path):
            errors.append("O caminho da fonte TTF não existe.")
        elif Path(font_path).suffix.lower() != ".ttf":
            errors.append("A fonte deve ser um arquivo .ttf.")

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
                    test_file.unlink(missing_ok=True)
                except TypeError:
                    test_file.unlink()
            except Exception:
                errors.append("Sem permissão para escrever na pasta de saída.")

    return errors


# ----------------------------------------------------------------------
# Funções de imagem (helpers)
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


def _save_image_with_suffix(img_rgba: Image.Image, src_path: str, out_dir: str) -> str:
    out_dir = str(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    src = Path(src_path)
    stem, ext = src.stem, src.suffix.lower()
    out_name = f"{stem}_wm{ext if ext in ('.png', '.jpg', '.jpeg', '.webp') else '.png'}"
    out_path = Path(out_dir) / out_name

    try:
        if out_path.suffix.lower() in (".jpg", ".jpeg"):
            img_rgb = img_rgba.convert("RGB")
            img_rgb.save(out_path, quality=92, optimize=True)
        else:
            img_rgba.save(out_path)
        return str(out_path)
    except PermissionError as e:
        raise PermissionError("Sem permissão para gravar arquivo na pasta de saída.") from e
    except OSError as e:
        raise OSError("Falha ao salvar a imagem processada (disco cheio? caminho inválido?).") from e


# ----------------------------------------------------------------------
# Lógica de Processamento (com wrappers)
# ----------------------------------------------------------------------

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
) -> str:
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
    return _save_image_with_suffix(result, image_path, output_path)


def apply_watermark_image(
    image_path: str,
    output_path: str,
    watermark_path: str,
    position: str = "bottom_right",
    opacity_pct: int = 40,
    scale_pct: int = 20,
    rotation: int = 0,
    margin: int = 16,
) -> str:
    base = Image.open(image_path).convert("RGBA")
    W, _ = base.size

    wm = Image.open(watermark_path).convert("RGBA")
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
    return _save_image_with_suffix(result, image_path, output_path)


# ### MODIFICADO ###: Função atualizada para progresso e cancelamento
def process_batch(
    file_paths: List[str], 
    settings: Dict, 
    output_dir: str, 
    log_file: str = DEFAULT_LOG_FILE,
    progress_queue: Optional[queue.Queue] = None,
    cancel_event: Optional[threading.Event] = None
) -> None:
    """Processa uma lista de arquivos, reportando progresso e permitindo cancelamento."""
    
    os.makedirs(output_dir, exist_ok=True)
    log_exists = os.path.exists(log_file)

    with open(log_file, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not log_exists:
            writer.writerow(["filename", "status", "output_path", "error"])
        
        processed_count = 0
        total_files = len(file_paths)
        
        for p in file_paths:
            # --- Início: Verificação de Cancelamento ---
            if cancel_event and cancel_event.is_set():
                if progress_queue:
                    # Informa a UI que o loop parou por cancelamento
                    progress_queue.put(("cancelled", processed_count))
                break # Sai do loop 'for'
            # --- Fim: Verificação de Cancelamento ---
                
            out_path = ""
            try:
                if settings["watermark_mode"] == "text":
                    out_path = apply_watermark_text(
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
                    out_path = apply_watermark_image(
                        image_path=p,
                        output_path=output_dir,
                        watermark_path=wm_img,
                        position=settings.get("position", "bottom_right"),
                        opacity_pct=int(settings.get("opacity", 40)),
                        scale_pct=int(settings.get("scale_pct", 20)),
                        rotation=int(settings.get("rotation", 0)),
                        margin=int(settings.get("margin", 16)),
                    )
                writer.writerow([p, "ok", out_path, ""])
            except MemoryError:
                writer.writerow([p, "error", "", "Memória insuficiente para processar esta imagem."])
            except FileNotFoundError as e:
                writer.writerow([p, "error", "", str(e)])
            except Exception as e:
                writer.writerow([p, "error", "", f"{type(e).__name__}: {e}"])
            
            # --- Início: Reporte de Progresso ---
            processed_count += 1
            if progress_queue:
                # Envia uma mensagem para a fila (UI)
                progress_queue.put(("progress", processed_count, total_files))
            # --- Fim: Reporte de Progresso ---

    # --- Início: Reporte de Conclusão ---
    if progress_queue:
        # Se não tiver sido cancelado, envia "done"
        if not (cancel_event and cancel_event.is_set()):
            progress_queue.put(("done", processed_count))
    # --- Fim: Reporte de Conclusão ---