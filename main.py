# -*- coding: utf-8 -*-

import tkinter as tk
from tkinter import messagebox

# Tenta importar os módulos da aplicação
try:
    from app_gui import App
    from core_logic import APP_NAME
except Exception as e:
    # Erro crítico: um dos arquivos .py está faltando ou o Pillow não foi
    # tratado corretamente no app_gui.
    print(f"ERRO FATAL NA INICIALIZAÇÃO: {e}")
    # Tenta mostrar um messagebox como último recurso
    try:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "Erro Crítico",
            f"Não foi possível iniciar a aplicação.\n\n"
            f"Verifique se 'app_gui.py' e 'core_logic.py' existem "
            f"e se 'Pillow' está instalado.\n\n"
            f"Erro: {e}"
        )
    except Exception:
        pass # Falha silenciosa se nem o Tkinter puder iniciar
    
    # Encerra o script
    raise SystemExit

# ----------------------------------------------------------------------
# Ponto de entrada
# ----------------------------------------------------------------------
if __name__ == "__main__":
    try:
        app = App()
        app.mainloop()
    except Exception as e:
        # Pega qualquer erro fatal não capturado pelo 'safe_ui_action'
        try:
            messagebox.showerror(APP_NAME, f"Erro fatal:\n{type(e).__name__}: {e}")
        except Exception:
            print("Erro fatal:", e)
        raise