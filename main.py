import tkinter as tk
from tkinter import messagebox

try:
    from app_gui import App
    from core_logic import APP_NAME
except Exception as e:
    print(f"ERRO FATAL NA INICIALIZAÇÃO: {e}")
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
        pass 
    
    raise SystemExit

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