"""Punto de entrada de la aplicación Ilahi (antes 'HymnChords' en el código)."""

from __future__ import annotations
import os
import sys
import tkinter as tk

from database.config import load_config
from database.db import Database
from ui.app import App
from utils.logging_setup import setup_logging
from utils.resources import resource_path


def _apply_hidpi_scaling(root: tk.Tk) -> None:
    """Escala la UI en pantallas de alta densidad (HiDPI/Retina) en Linux.

    Tk no detecta bien el DPI bajo XWayland: en un panel Retina asume ~96 DPI y
    dibuja todo a la mitad de tamaño ("tiny"). Hacen falta DOS palancas, porque
    afectan a widgets distintos y no se pisan entre sí:

    - ``tk scaling``: escala las fuentes de tkinter puro (la grilla de acordes).
      CustomTkinter lo ignora.
    - ``ctk.set_widget/window_scaling``: escala los widgets de CustomTkinter
      (barra, botones, paneles). En Linux se queda en 1.0 por defecto.

    Solo en Linux; Windows/macOS no se tocan. Se ajusta sin editar código con la
    variable de entorno HYMNCHORDS_SCALE (ej. HYMNCHORDS_SCALE=2.5). 0 o
    negativo lo desactiva.
    """
    if not sys.platform.startswith("linux"):
        return
    try:
        factor = float(os.environ.get("HYMNCHORDS_SCALE", "2.0"))
    except ValueError:
        factor = 2.0
    if factor <= 0:
        return
    import customtkinter as ctk

    root.tk.call("tk", "scaling", factor)   # tkinter puro (grilla de acordes)
    ctk.set_widget_scaling(factor)          # widgets CustomTkinter
    ctk.set_window_scaling(factor)


def main() -> None:
    setup_logging()
    config = load_config()
    db = Database(config)
    db.init_schema()
    db.backup("startup")  # respaldo al arrancar (una vez por sesión)

    root = tk.Tk()
    _apply_hidpi_scaling(root)
    root.title("Ilahi")
    root.geometry("1200x750")
    root.minsize(900, 600)
    try:
        if sys.platform.startswith("linux"):
            # tkinter en Linux no lee .ico: se usa un PNG con iconphoto.
            root.iconphoto(
                True,
                tk.PhotoImage(file=str(resource_path("assets/ilahi.png"))))
        else:
            root.iconbitmap(str(resource_path("assets/ilahi.ico")))
    except (tk.TclError, OSError):
        pass  # sin ícono no es fatal

    App(root, db)
    root.mainloop()


if __name__ == "__main__":
    main()
