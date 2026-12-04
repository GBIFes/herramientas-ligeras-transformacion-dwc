# -*- coding: utf-8 -*-
"""
Módulo 6: Punto de entrada principal de la aplicación.
"""

import tkinter as tk
from app_gui import ConversorGBIFApp


def main():
    root = tk.Tk()
    ConversorGBIFApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()