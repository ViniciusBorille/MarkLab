# -*- coding: utf-8 -*-
from __future__ import annotations

import os 
import csv
import traceback
import functools
import time 
import threading 
import queue 
import winsound 
import sys  
from pathlib import Path
from typing import Dict, List, Optional, Callable

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog, Menu 
except ImportError:
    print("Falha ao carregar Tkinter. Verifique sua instalação do Python.")
    raise

try:
    import ttkbootstrap as ttk
    BOOTSTRAP_ENABLED = True
except ImportError:
    print("AVISO: 'ttkbootstrap' não instalado. A usar o tema clássico.")
    from tkinter import ttk 
    BOOTSTRAP_ENABLED = False

try:
    from tkinterdnd2 import TkinterDnD, DND_FILES
    DND_ENABLED = True
    RootClass = TkinterDnD.Tk
except ImportError:
    print("AVISO: 'tkinterdnd2' não instalado. Drag-and-drop desativado.")
    DND_ENABLED = False
    RootClass = tk.Tk

try:
    from PIL import Image, ImageTk
except ImportError:
    root = tk.Tk()
    root.withdraw()
    messagebox.showerror("Dependência ausente", "O pacote 'Pillow' não está instalado.\n\nInstale com:\n\n    pip install pillow")
    raise

try:
    import core_logic as core
except ImportError:
    root = tk.Tk()
    root.withdraw()
    messagebox.showerror("Erro de Módulo", "O arquivo 'core_logic.py' não foi encontrado.\n\nCertifique-se de que ele está na mesma pasta.")
    raise

# ----------------------------------------------------------------------
# Utilitários de erro e logging da UI
# ----------------------------------------------------------------------

def get_base_path():
    """Obtém o caminho base para o executável ou script."""
    if hasattr(sys, '_MEIPASS'):
        return sys._MEIPASS
    return os.path.abspath(os.path.dirname(__file__))

def _play_sound(sound_name: str):
    """Reproduz um ficheiro .wav da pasta 'sounds' de forma assíncrona."""
    try:
        sound_path = os.path.join(get_base_path(), "sounds", f"{sound_name}.wav")
        if os.path.exists(sound_path):
            winsound.PlaySound(sound_path, winsound.SND_FILENAME | winsound.SND_ASYNC)
    except Exception as e:
        print(f"Aviso: Não foi possível reproduzir o som {sound_name}. Erro: {e}")


def safe_ui_action(fn: Callable) -> Callable:
    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        try:
            return fn(self, *args, **kwargs)
        except Exception as exc:
            try:
                with open(core.DEFAULT_LOG_FILE, "a", newline="", encoding="utf-8") as f:
                    writer = csv.writer(f)
                    writer.writerow(["internal", "error", "", f"{type(exc).__name__}: {exc}"])
                    tb = traceback.format_exc().strip().splitlines()[-1]
                    writer.writerow(["trace", "error", "", tb])
            except Exception: pass
            try:
                messagebox.showerror(core.APP_NAME, f"Ocorreu um erro:\n\n{type(exc).__name__}: {exc}")
            except Exception:
                print("ERRO:", f"{type(exc).__name__}: {exc}")
    return wrapper

def show_warning(msg: str) -> None:
    _play_sound("warning") 
    try: messagebox.showwarning(core.APP_NAME, msg)
    except Exception: print("AVISO:", msg)

def show_info(msg: str) -> None:
    _play_sound("info") 
    try: messagebox.showinfo(core.APP_NAME, msg)
    except Exception: print("INFO:", msg)

def show_error(msg: str) -> None:
    _play_sound("error") 
    try:
        messagebox.showerror(core.APP_NAME, msg)
    except Exception:
        print("ERRO:", msg)


# ----------------------------------------------------------------------
# Aplicação Tkinter
# ----------------------------------------------------------------------
class App(RootClass): 
    def __init__(self):
        super().__init__()
        
        self.bell = lambda: None  # Silencia o 'bip' padrão do Tkinter
        
        if BOOTSTRAP_ENABLED:
            self.style = ttk.Style()
        
        self.settings: Dict = core.load_settings()
        self._apply_theme()
        
        self.title(core.APP_NAME)
        self.geometry("1100x640") 
        self.resizable(True, True)

        self.file_list: List[str] = []
        self.tk_prev = None 
        self.presets = core.load_presets()
        
        self.worker_thread: Optional[threading.Thread] = None
        self.progress_queue: Optional[queue.Queue] = None
        self.cancel_event: Optional[threading.Event] = None
        self.processing_start_time: float = 0.0

        if DND_ENABLED:
            try:
                self.drop_target_register(DND_FILES)
                self.dnd_bind('<<Drop>>', self.on_drop_files)
            except Exception as e:
                print(f"AVISO: Falha ao registar o drag-and-drop: {e}")
        
        self._build_ui()
        self._refresh_preset_listbox()


    def _build_ui(self):
        # --- Frame de Arquivos ---
        self.files_frame = ttk.Labelframe(self, text="Arquivos")
        self.files_frame.pack(fill="x", padx=12, pady=8)

        self.in_files_var = tk.StringVar(value="Nenhum arquivo selecionado")
        
        self.select_files_btn = ttk.Button(self.files_frame, text="Selecionar imagens...", command=self.on_pick_files, bootstyle="outline.secondary")
        self.select_files_btn.pack(side="left", padx=8, pady=8)
        
        ttk.Label(self.files_frame, textvariable=self.in_files_var).pack(side="left", padx=8)
        
        self.select_output_btn = ttk.Button(self.files_frame, text="Definir pasta de saída...", command=self.on_pick_output, bootstyle="outline.secondary")
        self.select_output_btn.pack(side="left", padx=8)
        
        self.out_dir_var = tk.StringVar(value=self.settings.get("last_output_dir", ""))
        self.out_dir_entry = ttk.Entry(self.files_frame, textvariable=self.out_dir_var, width=50)
        self.out_dir_entry.pack(side="left", padx=8)

        self.open_output_btn = ttk.Button(self.files_frame, text="Abrir Pasta", command=self.on_open_output_dir, bootstyle="outline.secondary")
        self.open_output_btn.pack(side="left", padx=(0, 8)) 

        # --- Frame de Opções ---
        self.opts_frame = ttk.Labelframe(self, text="Opções de marca d'água")
        self.opts_frame.pack(fill="x", padx=12, pady=8)
        self.opts_frame.columnconfigure(4, weight=1)

        self.wm_mode = tk.StringVar(value=self.settings.get("watermark_mode", "text"))
        ttk.Radiobutton(self.opts_frame, text="Texto", value="text", variable=self.wm_mode, command=self._refresh_mode).grid(row=0, column=0, padx=8, pady=6, sticky="w")
        ttk.Radiobutton(self.opts_frame, text="Imagem", value="image", variable=self.wm_mode, command=self._refresh_mode).grid(row=0, column=1, padx=8, pady=6, sticky="w")
        ttk.Label(self.opts_frame, text="Texto:").grid(row=1, column=0, sticky="e", padx=8)
        self.text_var = tk.StringVar(value=self.settings.get("watermark_text", "SAMPLE"))
        self.text_entry = ttk.Entry(self.opts_frame, textvariable=self.text_var, width=40)
        self.text_entry.grid(row=1, column=1, columnspan=3, sticky="w", padx=8)
        ttk.Label(self.opts_frame, text="Logo (PNG/JPG/…):").grid(row=2, column=0, sticky="e", padx=8)
        self.wm_img_var = tk.StringVar(value=self.settings.get("watermark_image", ""))
        self.wm_img_entry = ttk.Entry(self.opts_frame, textvariable=self.wm_img_var, width=40)
        self.wm_img_entry.grid(row=2, column=1, sticky="w", padx=8)
        self.wm_img_btn = ttk.Button(self.opts_frame, text="Escolher...", command=self.on_pick_wm_image, bootstyle="outline.secondary")
        self.wm_img_btn.grid(row=2, column=2, sticky="w", padx=4)
        ttk.Label(self.opts_frame, text="Fonte TTF (opcional):").grid(row=3, column=0, sticky="e", padx=8)
        self.font_var = tk.StringVar(value=self.settings.get("font_path", ""))
        self.font_entry = ttk.Entry(self.opts_frame, textvariable=self.font_var, width=40)
        self.font_entry.grid(row=3, column=1, sticky="w", padx=8)
        self.font_btn = ttk.Button(self.opts_frame, text="Escolher...", command=self.on_pick_font, bootstyle="outline.secondary")
        self.font_btn.grid(row=3, column=2, sticky="w", padx=4)
        ttk.Label(self.opts_frame, text="Posição:").grid(row=4, column=0, sticky="e", padx=8)
        self.pos_var = tk.StringVar(value=self.settings.get("position", "bottom_right"))
        self.pos_cb = ttk.Combobox(self.opts_frame, textvariable=self.pos_var, values=["top_left", "top_right", "center", "bottom_left", "bottom_right"], width=17, state="readonly")
        self.pos_cb.grid(row=4, column=1, sticky="w", padx=8)
        ttk.Label(self.opts_frame, text="Opacidade (%):").grid(row=4, column=2, sticky="e")
        self.opacity_var = tk.IntVar(value=int(self.settings.get("opacity", 40)))
        self.opacity_spinbox = ttk.Spinbox(self.opts_frame, from_=0, to=100, increment=1, textvariable=self.opacity_var, width=6)
        self.opacity_spinbox.grid(row=4, column=3, sticky="w", padx=8)
        ttk.Label(self.opts_frame, text="Escala (% largura):").grid(row=5, column=0, sticky="e", padx=8)
        self.scale_var = tk.IntVar(value=int(self.settings.get("scale_pct", 20)))
        self.scale_spinbox = ttk.Spinbox(self.opts_frame, from_=1, to=100, increment=1, textvariable=self.scale_var, width=6)
        self.scale_spinbox.grid(row=5, column=1, sticky="w", padx=8)
        ttk.Label(self.opts_frame, text="Rotação (°):").grid(row=5, column=2, sticky="e")
        self.rot_var = tk.IntVar(value=int(self.settings.get("rotation", 0)))
        self.rot_spinbox = ttk.Spinbox(self.opts_frame, from_=-180, to=180, increment=1, textvariable=self.rot_var, width=6)
        self.rot_spinbox.grid(row=5, column=3, sticky="w", padx=8)
        ttk.Label(self.opts_frame, text="Margem (px):").grid(row=6, column=0, sticky="e", padx=8)
        self.margin_var = tk.IntVar(value=int(self.settings.get("margin", 16)))
        self.margin_spinbox = ttk.Spinbox(self.opts_frame, from_=0, to=200, increment=1, textvariable=self.margin_var, width=6)
        self.margin_spinbox.grid(row=6, column=1, sticky="w", padx=8)

        self.presets_frame = ttk.Labelframe(self.opts_frame, text="Presets")
        self.presets_frame.grid(row=0, column=4, rowspan=7, sticky="nsew", padx=10, pady=5)
        self.presets_frame.columnconfigure(0, weight=1)
        self.presets_frame.rowconfigure(0, weight=1) 
        list_container = ttk.Frame(self.presets_frame)
        list_container.grid(row=0, column=0, columnspan=2, sticky="nsew", padx=5, pady=5)
        list_container.rowconfigure(0, weight=1)
        list_container.columnconfigure(0, weight=1)
        self.preset_scrollbar = ttk.Scrollbar(list_container, orient="vertical")
        self.preset_listbox = tk.Listbox(list_container, yscrollcommand=self.preset_scrollbar.set, exportselection=False)
        self.preset_scrollbar.config(command=self.preset_listbox.yview)
        self.preset_scrollbar.pack(side="right", fill="y")
        self.preset_listbox.pack(side="left", fill="both", expand=True)
        self.preset_listbox.bind("<Double-Button-1>", self.on_apply_preset)
        btn_frame = ttk.Frame(self.presets_frame)
        btn_frame.grid(row=1, column=0, columnspan=2, pady=5)
        self.apply_preset_btn = ttk.Button(btn_frame, text="Aplicar", command=self.on_apply_preset, bootstyle="primary")
        self.apply_preset_btn.pack(side="left", padx=5)
        self.save_preset_btn = ttk.Button(btn_frame, text="Salvar", command=self.on_save_preset, bootstyle="outline.info")
        self.save_preset_btn.pack(side="left", padx=5)
        self.delete_preset_btn = ttk.Button(btn_frame, text="Apagar", command=self.on_delete_preset, bootstyle="outline.danger")
        self.delete_preset_btn.pack(side="left", padx=5)

        actions_frame = ttk.Frame(self)
        actions_frame.pack(fill="x", padx=12, pady=8)
        
        self.process_btn = ttk.Button(actions_frame, text="Processar Lote", command=self.on_process_batch, bootstyle="primary")
        self.process_btn.pack(side="left", padx=6)
        
        self.save_settings_btn = ttk.Button(actions_frame, text="Salvar Ajustes", command=self.on_save_settings, bootstyle="outline.secondary")
        self.save_settings_btn.pack(side="left", padx=6)
        
        self.preview_btn = ttk.Button(actions_frame, text="Pré-visualizar 1ª imagem", command=self.on_preview_one, bootstyle="outline.secondary")
        self.preview_btn.pack(side="left", padx=6)

        self.theme_toggle_btn = ttk.Button(actions_frame, text="Alternar Tema", command=self.on_toggle_theme, bootstyle="outline.secondary")
        self.theme_toggle_btn.pack(side="right", padx=6)

        self.progress_frame = ttk.Frame(self)
        
        self.progress_label_var = tk.StringVar(value="Iniciando...")
        self.progress_label = ttk.Label(self.progress_frame, textvariable=self.progress_label_var)
        self.progress_label.pack(side="left", padx=8, fill="x", expand=True)
        
        self.progress_bar = ttk.Progressbar(self.progress_frame, orient='horizontal', mode='determinate')
        self.progress_bar.pack(side="left", padx=8, fill="x", expand=True)

        self.cancel_btn = ttk.Button(self.progress_frame, text="Cancelar", command=self.on_cancel_processing, bootstyle="danger")
        self.cancel_btn.pack(side="right", padx=8)

        prev_frame = ttk.Labelframe(self, text="Pré-visualização")
        prev_frame.pack(fill="both", expand=True, padx=12, pady=8)
        self.preview = tk.Label(prev_frame, anchor="center")
        self.preview.pack(fill="both", expand=True)
        
        self._refresh_mode()
        self._update_widget_colors()

        
    def _refresh_preset_listbox(self):
        self.preset_listbox.delete(0, "end") 
        self.presets = core.load_presets() 
        for preset_name in sorted(self.presets.keys()):
            self.preset_listbox.insert("end", preset_name)

    # ---------------- Handlers (com @safe_ui_action) ----------------
    
    @safe_ui_action
    def on_pick_files(self):
        paths = filedialog.askopenfilenames(title="Selecione imagens", filetypes=[("Imagens", ".png;.jpg;.jpeg;.webp;.bmp"), ("Todos", ".*")], initialdir=self.settings.get("last_input_dir", str(Path.home())))
        if paths:
            valid = [p for p in paths if Path(p).suffix.lower() in core.SUPPORTED_IMG_EXT]
            skipped = len(paths) - len(valid)
            self.file_list = list(valid)
            self.in_files_var.set(f"{len(self.file_list)} arquivo(s) selecionado(s)")
            if self.file_list:
                self.settings["last_input_dir"] = str(Path(self.file_list[0]).parent)
            if skipped: show_warning(f"{skipped} arquivo(s) ignorado(s) por extensão não suportada.")

    @safe_ui_action
    def on_pick_output(self):
        out_dir = filedialog.askdirectory(title="Escolha a pasta de saída", initialdir=self.out_dir_var.get())
        if out_dir: self.out_dir_var.set(out_dir)

    @safe_ui_action
    def on_open_output_dir(self):
        out_dir = self.out_dir_var.get().strip()
        if not out_dir:
            show_warning("A pasta de saída não foi definida.")
            return
        norm_path = os.path.normpath(out_dir)
        if not os.path.isdir(norm_path):
            show_warning(f"A pasta não existe (ou não é um diretório):\n{norm_path}")
            return
        try:
            os.startfile(norm_path)
        except Exception as e:
            show_error(f"Não foi possível abrir a pasta:\n{e}")

    @safe_ui_action
    def on_pick_wm_image(self):
        p = filedialog.askopenfilename(title="Escolha a imagem de marca d'água", filetypes=[("Imagens", ".png;.jpg;.jpeg;.webp;.bmp"), ("Todos", ".*")], initialdir=self.settings.get("last_input_dir", str(Path.home())))
        if p:
            if Path(p).suffix.lower() not in core.SUPPORTED_IMG_EXT:
                show_warning("Extensão não suportada para a logo. Use PNG/JPG/JPEG/WebP/BMP.")
                return
            self.wm_img_var.set(p)

    @safe_ui_action
    def on_pick_font(self):
        p = filedialog.askopenfilename(title="Escolha a fonte TTF", filetypes=[("Fontes TrueType", ".ttf"), ("Todos", ".*")], initialdir=str(Path.home()))
        if p:
            if Path(p).suffix.lower() != ".ttf":
                show_warning("Selecione um arquivo .ttf válido.")
                return
            self.font_var.set(p)

    @safe_ui_action
    def on_save_settings(self):
        self._pull_settings_from_ui()
        errs = core.validate_settings(self.settings)
        if errs:
            messagebox.showerror(core.APP_NAME, "Erros de validação:\n- " + "\n- ".join(errs))
            return
        if core.save_settings(self.settings): show_info("Ajustes salvos em settings.json")
        else: show_warning("Não foi possível salvar as configurações.")

    @safe_ui_action
    def on_apply_preset(self, event=None):
        selected_indices = self.preset_listbox.curselection()
        if not selected_indices:
            show_warning("Selecione um preset na lista para aplicar.")
            return
        preset_name = self.preset_listbox.get(selected_indices[0])
        if preset_name not in self.presets:
            show_warning(f"Preset '{preset_name}' não encontrado.")
            return
        settings_to_apply = self.presets[preset_name]
        self._apply_settings_to_ui(settings_to_apply)
        show_info(f"Preset '{preset_name}' aplicado.")

    @safe_ui_action
    def on_save_preset(self):
        preset_name = simpledialog.askstring("Salvar Preset", "Digite um nome para este preset:", parent=self)
        if not preset_name or not preset_name.strip(): return 
        preset_name = preset_name.strip()
        if preset_name in self.presets:
            if not messagebox.askyesno("Confirmar", f"O preset '{preset_name}' já existe.\nDeseja sobrescrevê-lo?", parent=self):
                return
        current_settings = self._collect_current_settings()
        self.presets[preset_name] = current_settings
        if core.save_presets(self.presets):
            show_info(f"Preset '{preset_name}' salvo com sucesso!")
            self._refresh_preset_listbox() 
        else: show_warning("Falha ao salvar o preset.")

    @safe_ui_action
    def on_delete_preset(self):
        selected_indices = self.preset_listbox.curselection()
        if not selected_indices:
            show_warning("Selecione um preset na lista para apagar.")
            return
        selected_name = self.preset_listbox.get(selected_indices[0])
        if not messagebox.askyesno("Confirmar", f"Tem a certeza que deseja apagar o preset '{selected_name}'?", parent=self):
            return
        if selected_name in self.presets:
            del self.presets[selected_name]
            core.save_presets(self.presets)
            self._refresh_preset_listbox() 
            show_info(f"Preset '{selected_name}' apagado.")

    @safe_ui_action
    def on_preview_one(self):
        if not self.file_list:
            show_warning("Selecione pelo menos uma imagem para pré-visualizar.")
            return
        s = self._collect_current_settings()
        errs = core.validate_settings(s)
        if errs:
            messagebox.showerror(core.APP_NAME, "Erros de validação:\n- " + "\n- ".join(errs))
            return
        first = self.file_list[0]
        if not os.path.exists(first):
            messagebox.showerror(core.APP_NAME, "O primeiro arquivo selecionado não existe.")
            return
        tmp_out = Path(Path(first).parent) / "preview_output"
        os.makedirs(tmp_out, exist_ok=True)
        out_path_str = ""
        try:
            if s["watermark_mode"] == "text":
                out_path_str = core.apply_watermark_text(image_path=first, output_path=str(tmp_out), text=s["watermark_text"], position=s["position"], opacity_pct=int(s["opacity"]), scale_pct=int(s["scale_pct"]), rotation=int(s["rotation"]), margin=int(s["margin"]), font_path=s.get("font_path") or None)
            else:
                out_path_str = core.apply_watermark_image(image_path=first, output_path=str(tmp_out), watermark_path=s["watermark_image"], position=s["position"], opacity_pct=int(s["opacity"]), scale_pct=int(s["scale_pct"]), rotation=int(s["rotation"]), margin=int(s["margin"]))
        except Exception as e:
            messagebox.showerror(core.APP_NAME, f"Erro ao gerar pré-visualização:\n{e}")
            return
        out_path = Path(out_path_str)
        if not out_path.exists(): raise FileNotFoundError("Falha ao gerar a pré-visualização (arquivo de saída não encontrado).")
        im = Image.open(out_path)
        w = self.preview.winfo_width() or 600
        h = self.preview.winfo_height() or 360
        im.thumbnail((w, h))
        self.tk_prev = ImageTk.PhotoImage(im) 
        self.preview.configure(image=self.tk_prev)

    @safe_ui_action
    def on_drop_files(self, event):
        if not DND_ENABLED: return 
        try: paths = self.tk.splitlist(event.data)
        except Exception: paths = event.data.strip('{}').split('} {')
        if not paths: return
        new_valid_files = [p for p in paths if Path(p).suffix.lower() in core.SUPPORTED_IMG_EXT and os.path.exists(p)]
        skipped = len(paths) - len(new_valid_files)
        current_files = set(self.file_list)
        added_count = 0
        for f in new_valid_files:
            if f not in current_files:
                self.file_list.append(f)
                current_files.add(f)
                added_count += 1
        self.in_files_var.set(f"{len(self.file_list)} arquivo(s) selecionado(s)")
        if new_valid_files: self.settings["last_input_dir"] = str(Path(new_valid_files[0]).parent)
        info_msg = f"{added_count} nova(s) imagem(ns) adicionada(s) por drag-and-drop."
        if skipped > 0: info_msg += f"\n{skipped} arquivo(s) ignorado(s) (extensão ou caminho inválido)."
        show_info(info_msg)

    # ---------------- Lógica de Processamento (Threads) ----------------

    @safe_ui_action
    def on_process_batch(self):
        if self.worker_thread and self.worker_thread.is_alive():
            show_warning("Um processo já está em andamento.")
            return

        if not self.file_list:
            show_warning("Selecione imagens para processar.")
            return
        out_dir = self.out_dir_var.get().strip()
        s = self._collect_current_settings()
        errs = core.validate_settings(s, file_list=self.file_list, out_dir=out_dir)
        if errs:
            messagebox.showerror(core.APP_NAME, "Erros de validação:\n- " + "\n- ".join(errs))
            return

        core.save_settings(s)
        
        self._set_controls_state(enabled=False)
        self.progress_frame.pack(fill="x", padx=12, pady=(0, 8))
        self.progress_bar["value"] = 0
        self.progress_bar["maximum"] = len(self.file_list)
        self.progress_label_var.set("Iniciando...")
        self.cancel_btn.config(state="normal", text="Cancelar")

        self.progress_queue = queue.Queue()
        self.cancel_event = threading.Event()
        self.processing_start_time = time.time()

        self.worker_thread = threading.Thread(
            target=core.process_batch,
            args=(
                self.file_list, 
                s, 
                out_dir, 
                core.DEFAULT_LOG_FILE,
                self.progress_queue,
                self.cancel_event
            ),
            daemon=True 
        )
        
        self.worker_thread.start()
        self.after(100, self.check_progress_queue)

    @safe_ui_action
    def on_cancel_processing(self):
        if self.cancel_event:
            self.progress_label_var.set("Cancelando, por favor aguarde...")
            self.cancel_event.set()
            self.cancel_btn.config(state="disabled", text="Cancelando...")

    # ### CORRIGIDO ###: Lógica de loop para esvaziar a fila primeiro
    def check_progress_queue(self):
        """Verifica a fila de progresso da thread e atualiza a UI."""
        
        # Processa TODAS as mensagens na fila primeiro
        while True:
            try:
                msg = self.progress_queue.get(block=False)
            except queue.Empty:
                # A fila está vazia, sai do loop 'while'
                break

            # Se chegámos aqui, é porque lemos uma mensagem
            if msg[0] == "progress":
                count, total = msg[1], msg[2]
                self.progress_bar["value"] = count
                
                elapsed = time.time() - self.processing_start_time
                if count > 0 and elapsed > 0:
                    time_per_file = elapsed / count
                    remaining_files = total - count
                    remaining_time = remaining_files * time_per_file
                    
                    if remaining_time > 60:
                        label_text = f"Processando {count}/{total} (Restam: {remaining_time/60:.0f} min)"
                    else:
                        label_text = f"Processando {count}/{total} (Restam: {remaining_time:.0f} s)"
                    self.progress_label_var.set(label_text)
                else:
                    self.progress_label_var.set(f"Processando {count}/{total}...")
            
            elif msg[0] == "cancelled":
                self.on_processing_finished(cancelled=True)
                return # Para de verificar
                
            elif msg[0] == "done":
                self.on_processing_finished(cancelled=False)
                return # Para de verificar

        # Se saímos do loop 'while', a fila está vazia.
        # Agora, verificamos se a thread ainda está viva.
        if self.worker_thread and self.worker_thread.is_alive():
            # Se sim, agenda a próxima verificação
            self.after(100, self.check_progress_queue)
        else:
            # Se não, a thread morreu SEM enviar "done" ou "cancelled".
            # Este é o VERDADEIRO erro inesperado.
            self.on_processing_finished(cancelled=False, unexpected=True)

    def on_processing_finished(self, cancelled: bool = False, unexpected: bool = False):
        self.progress_frame.pack_forget() 
        self._set_controls_state(enabled=True) 
        
        self.worker_thread = None
        self.progress_queue = None
        self.cancel_event = None

        if cancelled:
            show_warning("Processamento cancelado pelo utilizador.")
        elif unexpected:
            show_error("Ocorreu um erro inesperado e o processamento parou.")
        else:
            out_dir = self.out_dir_var.get().strip()
            show_info(f"Processamento finalizado!\nSaída: {out_dir}\nLog: {core.DEFAULT_LOG_FILE}")

    # ---------------- Helpers ----------------
    
    def _set_controls_state(self, enabled: bool):
        """Ativa ou desativa os controlos principais da UI."""
        state = "normal" if enabled else "disabled"
        
        self.select_files_btn.config(state=state)
        self.select_output_btn.config(state=state)
        self.open_output_btn.config(state=state) 
        self.process_btn.config(state=state)
        self.save_settings_btn.config(state=state)
        self.preview_btn.config(state=state)
        self.theme_toggle_btn.config(state=state)
        
        self.apply_preset_btn.config(state=state)
        self.save_preset_btn.config(state=state)
        self.delete_preset_btn.config(state=state)
        
        for frame in [self.opts_frame, self.files_frame]:
            for widget in frame.winfo_children():
                widget_type = widget.winfo_class()
                if widget_type in ('TEntry', 'TSpinbox', 'TCombobox', 'TRadiobutton', 'TButton'):
                    if widget == self.open_output_btn:
                        continue
                    widget.configure(state=state)
        
        self.process_btn.config(text="Processar Lote" if enabled else "Processando...", state=state)

    @safe_ui_action
    def on_toggle_theme(self):
        if not BOOTSTRAP_ENABLED:
            show_warning("O 'ttkbootstrap' não está instalado. Não é possível trocar o tema.")
            return
        
        current_theme = self.settings.get("theme", "dark")
        new_theme = "light" if current_theme == "dark" else "dark"
        self.settings['theme'] = new_theme
        
        self._apply_theme()
        self._update_widget_colors()
        core.save_settings(self.settings)

    def _apply_theme(self):
        if not BOOTSTRAP_ENABLED:
            return
        try:
            theme_name = 'litera' if self.settings.get('theme') == 'light' else 'darkly'
            self.style.theme_use(theme_name)
        except tk.TclError:
            pass 

    def _update_widget_colors(self):
        if not BOOTSTRAP_ENABLED:
            return
        
        try:
            self.preview.configure(background=self.style.colors.bg)
            
            self.preset_listbox.configure(
                background=self.style.colors.inputbg,
                foreground=self.style.colors.inputfg,
                selectbackground=self.style.colors.primary,
                selectforeground=self.style.colors.inputbg,
                borderwidth=0,
                highlightthickness=0
            )
        except Exception:
            pass 

    def _apply_settings_to_ui(self, settings: Dict):
        self.wm_mode.set(settings.get("watermark_mode", "text"))
        self.text_var.set(settings.get("watermark_text", "SAMPLE"))
        self.wm_img_var.set(settings.get("watermark_image", ""))
        self.pos_var.set(settings.get("position", "bottom_right"))
        self.opacity_var.set(int(settings.get("opacity", 40)))
        self.scale_var.set(int(settings.get("scale_pct", 20)))
        self.rot_var.set(int(settings.get("rotation", 0)))
        self.margin_var.set(int(settings.get("margin", 16)))
        self.out_dir_var.set(settings.get("last_output_dir", str(Path.home() / "output")))
        self.font_var.set(settings.get("font_path", ""))
        self._refresh_mode()

    def _pull_settings_from_ui(self):
        self.settings.update(self._collect_current_settings())

    def _collect_current_settings(self) -> Dict:
        base = self.settings.copy()
        base.update({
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
            "theme": self.settings.get("theme", "dark") 
        })
        return base

    def _refresh_mode(self):
        is_text = self.wm_mode.get() == "text"
        state_text = "normal" if is_text else "disabled"
        state_img = "disabled" if is_text else "normal"
        state_font = "normal" if is_text else "disabled" 

        if hasattr(self, 'text_entry'):
            self.text_entry.configure(state=state_text)
            self.font_entry.configure(state=state_font)
            self.font_btn.configure(state=state_font)
            self.wm_img_entry.configure(state=state_img)
            self.wm_img_btn.configure(state=state_img)