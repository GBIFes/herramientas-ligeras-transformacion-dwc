import tkinter as tk

from tkinter import messagebox

from ih_database_manager import (
    IHDatabaseManager
)

from ih_explorer import (
    IHExplorer
)


class IHStartup:

    def __init__(self):

        self.manager = (
            IHDatabaseManager()
        )

    def run(self):

        if not (
            self.manager
            .database_exists()
        ):

            self.first_time()

            return

        stats = (
            self.manager
            .catalog_statistics()
        )

        choice = (
            messagebox.askyesnocancel(
                "Index Herbariorum",

                (
                    f"Base encontrada\n\n"
                    f"Instituciones: "
                    f"{stats['institutions']}\n\n"

                    "Si = usar base local\n"
                    "No = actualizar base\n"
                    "Cancelar = "
                    "modo online"
                )
            )
        )

        if choice is False:

            self.rebuild()

        else:

            self.open_explorer()

    def first_time(self):

        create = (
            messagebox.askyesno(
                "Index Herbariorum",

                (
                    "No existe base local.\n\n"

                    "¿Descargar catalogo "
                    "completo?"
                )
            )
        )

        if create:

            self.rebuild()

        else:

            self.open_explorer()

    def rebuild(self):

        try:

            total = (
                self.manager
                .rebuild_database()
            )

        except Exception as exc:

            messagebox.showerror(
                "Error",
                str(exc)
            )

            return

        messagebox.showinfo(
            "Completed",

            (
                f"{total} institutions "
                f"loaded."
            )
        )

        self.open_explorer()

    def open_explorer(self):

        root = tk.Tk()

        app = IHExplorer(
            root
        )

        root.mainloop()


def main():

    root = tk.Tk()

    root.withdraw()

    startup = (
        IHStartup()
    )

    startup.run()


if __name__ == "__main__":

    main()
