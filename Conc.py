import os
import shutil
import threading
import subprocess
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

SKIP = {".thumbnails", "cache", ".cache", "LOST.DIR", "Android", "System Volume Information"}
EXTS = {
    "Все": None,
    "Фото": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"},
    "Видео": {".mp4", ".mkv", ".avi", ".mov", ".3gp"},
    "Музыка": {".mp3", ".wav", ".flac", ".ogg", ".aac"},
    "Документы": {".pdf", ".txt", ".docx", ".xlsx", ".pptx", ".csv"},
    "APK": {".apk"},
}
BG = "#141720"
FG = "#e8ecf5"
ACCENT = "#3f8cff"
CARD = "#232938"


def hs(n):
    for u in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if n < 1024:
            return f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} ПБ"


class App:
    def __init__(self, root):
        self.root = root
        root.title("File Sorter")
        root.geometry("1020x700")
        root.configure(bg=BG)

        self.style = ttk.Style()
        try:
            self.style.theme_use("clam")
        except Exception:
            pass
        self.style.configure(".", background=BG, foreground=FG, fieldbackground=CARD)
        self.style.configure("TButton", background=CARD, foreground=FG, borderwidth=0, padding=6)
        self.style.map("TButton", background=[("active", ACCENT)], foreground=[("active", FG)])
        self.style.configure("TLabel", background=BG, foreground=FG)
        self.style.configure("TEntry", fieldbackground=CARD, foreground=FG, insertcolor=FG)
        self.style.configure("TCombobox", fieldbackground=CARD, foreground=FG,
                             background=CARD, arrowcolor=FG)
        self.style.map("TCombobox",
                       fieldbackground=[("readonly", CARD)],
                       foreground=[("readonly", FG)],
                       selectbackground=[("readonly", CARD)],
                       selectforeground=[("readonly", FG)])
        self.style.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=FG,
                             rowheight=26, borderwidth=0)
        self.style.configure("Treeview.Heading", background="#2c3446", foreground=FG)
        self.style.map("Treeview", background=[("selected", ACCENT)], foreground=[("selected", FG)])
        self.style.configure("Horizontal.TProgressbar", troughcolor=CARD, background=ACCENT)

        self.folder = tk.StringVar(value=os.path.expanduser("~"))
        self.mode = "files"
        self.ext_filter = "Все"
        self.query = ""
        self.files, self.folders = [], []
        self.scan_running = False
        self.cancel_flag = False
        self.history = []
        self.sort_rev = True
        self._insert_token = 0
        self._search_job = None

        top = ttk.Frame(root, padding=8)
        top.pack(fill=tk.X)
        self.back_btn = ttk.Button(top, text="← Назад", command=self.go_back, state=tk.DISABLED)
        self.back_btn.pack(side=tk.LEFT, padx=(0, 6))
        ttk.Label(top, text="Папка:").pack(side=tk.LEFT)
        ttk.Entry(top, textvariable=self.folder, width=50).pack(side=tk.LEFT, padx=5, fill=tk.X, expand=True)
        ttk.Button(top, text="Выбрать", command=self.choose_folder).pack(side=tk.LEFT)
        ttk.Button(top, text="Сканировать", command=self.start_scan).pack(side=tk.LEFT, padx=4)

        self.free_lbl = ttk.Label(root, text="", padding=4)
        self.free_lbl.pack(fill=tk.X)
        self.update_free()

        prog = ttk.Frame(root, padding=4)
        prog.pack(fill=tk.X)
        self.progress = ttk.Progressbar(prog, mode="indeterminate")
        self.progress.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.progress_lbl = ttk.Label(prog, text="", width=18)
        self.progress_lbl.pack(side=tk.LEFT, padx=6)

        ctrl = ttk.Frame(root, padding=8)
        ctrl.pack(fill=tk.X)
        self.mode_btn = ttk.Button(ctrl, text="Режим: Файлы", command=self.toggle_mode)
        self.mode_btn.pack(side=tk.LEFT)
        ttk.Label(ctrl, text="  Фильтр:").pack(side=tk.LEFT)
        self.filter = ttk.Combobox(ctrl, state="readonly", width=14, values=list(EXTS.keys()))
        self.filter.current(0)
        self.filter.pack(side=tk.LEFT, padx=4)
        self.filter.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        ttk.Label(ctrl, text="  Поиск:").pack(side=tk.LEFT)
        self.search = ttk.Entry(ctrl, width=25)
        self.search.pack(side=tk.LEFT, padx=4)
        self.search.bind("<KeyRelease>", self.on_search_delayed)

        self.status = ttk.Label(root, text="Готов", padding=6)
        self.status.pack(fill=tk.X)

        self.tree = ttk.Treeview(root, columns=("size", "name", "path"), show="headings")
        self.tree.heading("size", text="Размер", command=self.sort_size)
        self.tree.heading("name", text="Имя")
        self.tree.heading("path", text="Путь")
        self.tree.column("size", width=100, anchor=tk.E)
        self.tree.column("name", width=260, anchor=tk.W)
        self.tree.column("path", width=600, anchor=tk.W)
        self.tree.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        self.tree.bind("<Double-1>", self.on_dbl)
        self.tree.bind("<Button-3>", self.on_rclick)
        self.tree.bind("<Delete>", lambda e: self.delete_sel())

        bottom = ttk.Frame(root, padding=8)
        bottom.pack(fill=tk.X)
        ttk.Button(bottom, text="Удалить", command=self.delete_sel).pack(side=tk.LEFT)
        ttk.Button(bottom, text="Открыть папку", command=self.open_folder).pack(side=tk.LEFT, padx=6)
        self.cancel_btn = ttk.Button(bottom, text="Отмена", command=self.cancel, state=tk.DISABLED)
        self.cancel_btn.pack(side=tk.RIGHT)

    # --- Навигация ---
    def choose_folder(self):
        d = filedialog.askdirectory(initialdir=self.folder.get())
        if d:
            self.history.append(self.folder.get())
            self.folder.set(d)
            self.start_scan()

    def go_back(self):
        if self.history:
            self.folder.set(self.history.pop())
            self.back_btn.config(state=tk.NORMAL if self.history else tk.DISABLED)
            self.start_scan()

    def enter(self, path):
        self.history.append(self.folder.get())
        self.folder.set(path)
        self.back_btn.config(state=tk.NORMAL)
        self.start_scan()

    def update_free(self):
        try:
            t, u, f = shutil.disk_usage(self.folder.get() or os.path.expanduser("~"))
            self.free_lbl.config(text=f"Занято: {hs(u)} / {hs(t)}   Свободно: {hs(f)}")
        except Exception:
            self.free_lbl.config(text="")

    # --- Поиск с задержкой ---
    def on_search_delayed(self, *args):
        if self._search_job:
            self.root.after_cancel(self._search_job)
        self._search_job = self.root.after(300, self.refresh)

    # --- Сканирование ---
    def start_scan(self):
        if self.scan_running:
            return
        d = self.folder.get().strip()
        if not os.path.isdir(d):
            messagebox.showerror("Ошибка", "Папка не найдена")
            return
        self.scan_running = True
        self.cancel_flag = False
        self.cancel_btn.config(state=tk.NORMAL)
        self.status.config(text="Сканирование...")
        self.progress.start(10)
        self.progress_lbl.config(text="Сканирование...")
        self.tree.delete(*self.tree.get_children())
        threading.Thread(target=self.scan_thread, args=(d,), daemon=True).start()

    def cancel(self):
        self.cancel_flag = True
        self.status.config(text="Отмена...")

    def scan_thread(self, d):
        try:
            files, fsizes = [], {}
            n_files = 0
            for dp, dirs, names in os.walk(d, onerror=lambda e: None):
                if self.cancel_flag:
                    self.root.after(0, lambda: self.finish([], [], "Отменено"))
                    return
                dirs[:] = [x for x in dirs if x not in SKIP and not x.startswith(".")]
                total = 0
                for nm in names:
                    p = os.path.join(dp, nm)
                    try:
                        st = os.stat(p)
                        files.append((st.st_size, p))
                        total += st.st_size
                    except OSError:
                        pass
                    n_files += 1
                    if n_files % 500 == 0:
                        self.root.after(0, lambda n=n_files: self.status.config(
                            text=f"Сканирование... файлов: {n}"))
                if total:
                    fsizes[dp] = total
            files.sort(reverse=True)
            folders = sorted(((s, p) for p, s in fsizes.items()), reverse=True)
            self.root.after(0, lambda: self.finish(files, folders, "Готово"))
        except Exception as e:
            self.root.after(0, lambda: self.finish([], [], f"Ошибка: {e}"))

    def finish(self, files, folders, text):
        self.progress.stop()
        self.progress_lbl.config(text="Готово")
        self.scan_running = False
        self.cancel_btn.config(state=tk.DISABLED)
        self.files, self.folders = files, folders
        self.update_free()
        self.refresh()
        self.status.config(text=text)
        self.back_btn.config(state=tk.NORMAL if self.history else tk.DISABLED)

    # --- Отображение ---
    def toggle_mode(self):
        self.mode = "folders" if self.mode == "files" else "files"
        self.mode_btn.config(text="Режим: Папки" if self.mode == "folders" else "Режим: Файлы")
        self.refresh()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        self._insert_token += 1
        token = self._insert_token

        q = self.search.get().strip().lower()
        exts = EXTS.get(self.filter.get())
        if self.mode == "files":
            data = [(s, p) for s, p in self.files if q in os.path.basename(p).lower()
                    and (exts is None or os.path.splitext(p)[1].lower() in exts)]
        else:
            data = [(s, p) for s, p in self.folders if q in os.path.basename(p).lower()]

        total = sum(s for s, _ in data)
        self.status.config(text=f"Показано: {len(data)}, сумма: {hs(total)}")

        limit = 1000 if not q else 300
        self._insert_chunk(data[:limit], 0, token)

    def _insert_chunk(self, data, start, token):
        if token != self._insert_token:
            return
        if start >= len(data):
            return
        chunk = data[start:start + 200]
        for s, p in chunk:
            self.tree.insert("", tk.END, values=(
                hs(s),
                os.path.basename(p) if self.mode == "files" else p,
                p
            ))
        self.root.after(1, lambda: self._insert_chunk(data, start + 200, token))

    def sort_size(self):
        self.sort_rev = not self.sort_rev
        (self.files if self.mode == "files" else self.folders).sort(reverse=self.sort_rev)
        self.refresh()

    # --- Действия ---
    def on_dbl(self, e):
        sel = self.tree.selection()
        if not sel:
            return
        p = self.tree.item(sel[0], "values")[2]
        if self.mode == "files":
            self.open_folder(p)
        else:
            self.enter(p)

    def on_rclick(self, event):
        row = self.tree.identify_row(event.y)
        if not row:
            return
        self.tree.selection_set(row)
        p = self.tree.item(row, "values")[2]
        menu = tk.Menu(self.root, tearoff=0, bg=CARD, fg=FG,
                       activebackground=ACCENT, activeforeground=FG)
        menu.add_command(label="Открыть папку", command=lambda: self.open_folder(p))
        menu.add_command(label="Копировать путь", command=lambda: self.copy_path(p))
        menu.add_command(label="Переименовать", command=lambda: self.rename(p))
        menu.add_separator()
        menu.add_command(label="Удалить", command=lambda: self.delete_sel(p))
        menu.tk_popup(event.x_root, event.y_root)

    def copy_path(self, p):
        self.root.clipboard_clear()
        self.root.clipboard_append(p)
        self.status.config(text=f"Скопировано: {p}")

    def rename(self, p):
        new = filedialog.asksaveasfilename(initialdir=os.path.dirname(p),
                                           initialfile=os.path.basename(p),
                                           title="Новое имя")
        if not new:
            return
        try:
            os.rename(p, new)
            self.status.config(text=f"Переименовано: {os.path.basename(new)}")
            self.start_scan()
        except Exception as e:
            messagebox.showerror("Ошибка", str(e))

    def open_folder(self, p=None):
        if p is None:
            sel = self.tree.selection()
            if not sel:
                return
            p = self.tree.item(sel[0], "values")[2]
        try:
            if os.path.isfile(p):
                self.reveal_file(p)
            elif os.path.isdir(p):
                os.startfile(p)
            else:
                messagebox.showinfo("Открыть", "Файл или папка не найдены")
        except Exception as e:
            messagebox.showerror("Ошибка", str(e))

    def reveal_file(self, path):
        """Открыть проводник и выделить файл через PowerShell (без VBS)."""
        path = os.path.abspath(path)
        ps_cmd = f'Start-Process explorer.exe -ArgumentList \'/select,"{path}"\''
        try:
            subprocess.Popen(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
            )
        except Exception:
            os.startfile(os.path.dirname(path))

    def delete_sel(self, p=None):
        if p is None:
            sel = self.tree.selection()
            if not sel:
                return
            p = self.tree.item(sel[0], "values")[2]
        if not os.path.isfile(p):
            messagebox.showinfo("Удаление", "Это папка, а не файл")
            return
        if not messagebox.askyesno("Удаление", f"Удалить файл?\n{os.path.basename(p)}"):
            return
        try:
            os.remove(p)
            self.status.config(text=f"Удалён: {os.path.basename(p)}")
            self.refresh()
        except Exception as e:
            messagebox.showerror("Ошибка", str(e))


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()