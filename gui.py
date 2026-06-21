import tkinter as tk 
from tkinter import filedialog, messagebox
import customtkinter as ctk
import threading
import os
from datetime import datetime, timedelta
from manager import download_all_links, toggle_pause, pause_flag

ctk.set_appearance_mode("System")
ctk.set_default_color_theme("blue")

class DownloadManagerApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Smart Download Manager")
        self.geometry("800x820")

        self.links = []
        self.download_path = tk.StringVar(value=os.getcwd())
        self.remaining = 0
        self.cancel_flag = threading.Event()
        self.download_active = False

        self.setup_ui()
        self.start_scheduler_monitoring()

    def setup_ui(self):
        ctk.CTkLabel(self, text="Add Download Link:").pack(pady=(10, 0))
        self.link_input = ctk.CTkEntry(self, width=500)
        self.link_input.pack(pady=(5, 0))
        ctk.CTkButton(self, text="Add Link", command=self.add_link).pack(pady=(5, 10))

        self.link_box = tk.Listbox(self, width=110, height=10)
        self.link_box.pack(pady=(5, 5))

        ctk.CTkButton(self, text="Clear Links", command=self.clear_links).pack(pady=10)

        path_frame = ctk.CTkFrame(self)
        path_frame.pack(pady=5)
        ctk.CTkLabel(path_frame, text="Download Path:").grid(row=0, column=0, padx=10)
        self.path_entry = ctk.CTkEntry(path_frame, textvariable=self.download_path, width=400)
        self.path_entry.grid(row=0, column=1)
        ctk.CTkButton(path_frame, text="Browse", command=self.browse_folder).grid(row=0, column=2, padx=10)

        time_frame = ctk.CTkFrame(self)
        time_frame.pack(pady=15)

        self.start_hour = ctk.CTkComboBox(time_frame, values=[f"{i:02}" for i in range(24)], width=60)
        self.start_minute = ctk.CTkComboBox(time_frame, values=[f"{i:02}" for i in range(60)], width=60)
        self.end_hour = ctk.CTkComboBox(time_frame, values=[f"{i:02}" for i in range(24)], width=60)
        self.end_minute = ctk.CTkComboBox(time_frame, values=[f"{i:02}" for i in range(60)], width=60)

        self.start_hour.set("00")
        self.start_minute.set("00")
        self.end_hour.set("23")
        self.end_minute.set("59")

        ctk.CTkLabel(time_frame, text="Start Hour:").grid(row=0, column=0)
        self.start_hour.grid(row=0, column=1, padx=5)
        ctk.CTkLabel(time_frame, text="Start Minute:").grid(row=0, column=2)
        self.start_minute.grid(row=0, column=3, padx=5)
        ctk.CTkLabel(time_frame, text="End Hour:").grid(row=1, column=0)
        self.end_hour.grid(row=1, column=1, padx=5)
        ctk.CTkLabel(time_frame, text="End Minute:").grid(row=1, column=2)
        self.end_minute.grid(row=1, column=3, padx=5)

        self.countdown_label = ctk.CTkLabel(self, text="Scheduler Status: Manual Mode Active", font=("Arial", 12, "italic"), text_color="gray")
        self.countdown_label.pack(pady=5)

        self.auto_download_switch = ctk.CTkSwitch(self, text="Enable Automatic Scheduler Download", command=self.on_switch_toggle)
        self.auto_download_switch.pack(pady=10)

        ctk.CTkButton(self, text="Start Download", command=self.start_download).pack(pady=5)
        ctk.CTkButton(self, text="Pause/Resume", command=self.pause_resume).pack(pady=5)
        ctk.CTkButton(self, text="Cancel All & Clear", fg_color="#d9534f", hover_color="#c9302c", command=self.cancel_download).pack(pady=5)

        self.progress_label = ctk.CTkLabel(self, text="File: Waiting to start...", font=("Arial", 12, "bold"))
        self.progress_label.pack(pady=(10, 2))
        
        self.stats_label = ctk.CTkLabel(self, text="Progress: 0 MB / 0 MB | Speed: 0.00 MB/s", font=("Arial", 11))
        self.stats_label.pack(pady=(0, 10))

        self.progress_bar = ctk.CTkProgressBar(self, width=600)
        self.progress_bar.pack(pady=10)
        self.progress_bar.set(0)

        self.status_label = ctk.CTkLabel(self, text="")
        self.status_label.pack(pady=5)

    def start_scheduler_monitoring(self):
        """Spawns the loop clock synchronization check engine."""
        self.check_and_autoplay_scheduler()

    def on_switch_toggle(self):
        if not self.auto_download_switch.get():
            self.countdown_label.configure(text="Scheduler Status: Manual Mode Active", text_color="gray")

    def calculate_schedule_window(self):
        now = datetime.now()
        start_t = datetime.strptime(f"{self.start_hour.get()}:{self.start_minute.get()}", "%H:%M").replace(year=now.year, month=now.month, day=now.day)
        end_t = datetime.strptime(f"{self.end_hour.get()}:{self.end_minute.get()}", "%H:%M").replace(year=now.year, month=now.month, day=now.day)
        
        if end_t <= start_t:
            if now >= start_t:
                end_t += timedelta(days=1)
            elif now < end_t:
                start_t -= timedelta(days=1)
            else:
                end_t += timedelta(days=1)
        elif end_t < now:
            start_t += timedelta(days=1)
            end_t += timedelta(days=1)
            
        return start_t, end_t

    def check_and_autoplay_scheduler(self):
        """
        Runs every 1 second in the main loop thread interface layout context.
        If schedule hits matching conditions, it executes the system automatically.
        """
        if self.auto_download_switch.get():
            try:
                now = datetime.now()
                start_t, end_t = self.calculate_schedule_window()

                # 1. Update Countdown Display UI text
                if start_t <= now <= end_t:
                    time_left = end_t - now
                    hours, remainder = divmod(int(time_left.total_seconds()), 3600)
                    minutes, seconds = divmod(remainder, 60)
                    self.countdown_label.configure(
                        text=f"🟢 Active: Downloading now! Closes in {hours:02d}:{minutes:02d}:{seconds:02d}", 
                        text_color="#5cb85c"
                    )
                    
                    # CRITICAL CRITERIA: If time arrived, links are in queue, and thread isn't running -> AUTO LAUNCH!
                    if not self.download_active and self.link_box.size() > 0:
                        print("[Automation Control] Schedule reached! Auto-spawning task worker...")
                        self.start_download()
                else:
                    time_until = start_t - now
                    hours, remainder = divmod(int(time_until.total_seconds()), 3600)
                    minutes, seconds = divmod(remainder, 60)
                    self.countdown_label.configure(
                        text=f"⏰ Scheduled: Starts in {hours:02d}:{minutes:02d}:{seconds:02d}", 
                        text_color="#f0ad4e"
                    )
                    
                    # If time moves OUTSIDE the window boundary limit while active -> Trigger Cancel/Halt
                    if self.download_active:
                        print("[Automation Control] Schedule closed! Halting download pool...")
                        self.cancel_download()
                        self.status_label.configure(text="Auto-stopped: Schedule time closed.")
            except Exception as e:
                print(f"Timer visual error: {e}")
        
        # Loop recursion cycle hook line
        self.after(1000, self.check_and_autoplay_scheduler)

    def add_link(self):
        link = self.link_input.get().strip()
        if link:
            self.link_box.insert(tk.END, link)
            self.link_input.delete(0, tk.END)
            with open("links.txt", "a") as f:
                f.write(link + "\n")

    def browse_folder(self):
        folder_selected = filedialog.askdirectory()
        if folder_selected:
            self.download_path.set(folder_selected)

    def start_download(self):
        if self.link_box.size() == 0:
            return
        
        # Guard clause to ensure we don't spin up multiple duplicate threads
        if self.download_active:
            return

        self.remaining = self.link_box.size()
        self.cancel_flag.clear()
        self.download_active = True
        
        if not pause_flag.is_set():
            pause_flag.set()

        with open("links.txt", "w") as f:
            for i in range(self.link_box.size()):
                f.write(self.link_box.get(i) + "\n")

        is_auto_active = bool(self.auto_download_switch.get())
        chosen_path = self.download_path.get()

        t = threading.Thread(
            target=download_all_links,
            args=(
                int(self.start_hour.get()),
                int(self.start_minute.get()),
                int(self.end_hour.get()),
                int(self.end_minute.get()),
                is_auto_active,
                chosen_path,
                self.progress_wrapper,
                self.cancel_flag,
            ),
            daemon=True
        )
        t.start()
        self.status_label.configure(text="Download manager active...")

    def pause_resume(self):
        toggle_pause()
        if pause_flag.is_set():
            self.status_label.configure(text="Resumed")
        else:
            self.status_label.configure(text="Paused")

    def cancel_download(self):
        self.cancel_flag.set()
        self.download_active = False
        
        if not pause_flag.is_set():
            pause_flag.set()

        self.link_box.delete(0, tk.END)
        self.remaining = 0
        
        with open("links.txt", "w") as f:
            f.write("")
            
        self.progress_bar.set(0)
        self.progress_label.configure(text="File: Waiting to start...")
        self.stats_label.configure(text="Progress: 0 MB / 0 MB | Speed: 0.00 MB/s")
        self.status_label.configure(text="All tasks cancelled and links cleared.")

    def clear_links(self):
        self.link_box.delete(0, tk.END)
        self.status_label.configure(text="Links cleared.")
        with open("links.txt", "w") as f:
            f.write("")

    def update_progress(self, filename, percent, stats):
        def update():
            if self.cancel_flag.is_set():
                return
            self.progress_label.configure(text=f"Downloading: {filename} (Files left: {self.remaining})")
            self.stats_label.configure(text=stats)
            self.progress_bar.set(percent / 100)
            
            if percent == 100 and self.remaining > 0:
                self.remaining -= 1
        self.after(0, update)

    def progress_wrapper(self, filename, percent, stats=""):
        self.update_progress(filename, percent, stats)

if __name__ == "__main__":
    app = DownloadManagerApp()
    app.mainloop()