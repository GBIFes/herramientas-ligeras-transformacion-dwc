from tkinter import ttk


class StaffView(ttk.Frame):

    def __init__(
        self,
        parent
    ):

        super().__init__(parent)

        self.pack(
            fill="both",
            expand=True
        )

        self.listbox = ttk.Treeview(
            self,
            columns=("value",),
            show="headings"
        )

        self.listbox.heading(
            "value",
            text="Value"
        )

        self.listbox.pack(
            fill="both",
            expand=True
        )

    def load(
        self,
        values
    ):

        self.listbox.delete(
            *self.listbox.get_children()
        )

        for value in values:

            self.listbox.insert(
                "",
                "end",
                values=(value,)
            )