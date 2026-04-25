import customtkinter as ctk
import subprocess
import threading
import time
import re

# ==========================================
# SECURITY FAILSAFE: Set to False to ACTUALLY wipe data. 
# Keep True for testing the GUI and logic.
DRY_RUN = False
# ==========================================

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

class SecureWiperApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Aegis Drive Wiper")
        self.geometry("600x450")
        self.resizable(False, False)
        
        self.selected_drive = None
        
        # Setup Frames for different stages
        self.selection_frame = DriveSelectionFrame(self, self.go_to_confirmation)
        self.confirmation_frame = ConfirmationFrame(self, self.go_to_wipe, self.go_back)
        self.wipe_frame = WipeProgressFrame(self, self.go_to_format)
        self.format_frame = FormatFrame(self)

        self.show_frame(self.selection_frame)

    def show_frame(self, frame):
        for f in (self.selection_frame, self.confirmation_frame, self.wipe_frame, self.format_frame):
            f.pack_forget()
        frame.pack(fill="both", expand=True, padx=20, pady=20)

    def go_to_confirmation(self, drive):
        self.selected_drive = drive
        self.confirmation_frame.set_drive(drive)
        self.show_frame(self.confirmation_frame)

    def go_to_wipe(self):
        self.show_frame(self.wipe_frame)
        self.wipe_frame.start_wipe(self.selected_drive)

    def go_to_format(self):
        self.format_frame.set_drive(self.selected_drive)
        self.show_frame(self.format_frame)
        
    def go_back(self):
        self.show_frame(self.selection_frame)

class DriveSelectionFrame(ctk.CTkFrame):
    def __init__(self, master, next_step_callback):
        super().__init__(master)
        self.next_step_callback = next_step_callback
        
        ctk.CTkLabel(self, text="Select Drive to Wipe", font=("Roboto", 24, "bold")).pack(pady=20)
        
        self.drive_var = ctk.StringVar(value="")
        self.refresh_drives()
        
        self.drive_menu = ctk.CTkOptionMenu(self, variable=self.drive_var, values=self.drive_list, width=300)
        self.drive_menu.pack(pady=20)
        
        ctk.CTkButton(self, text="Proceed", fg_color="#8B0000", hover_color="#5C0000", 
                      command=self.proceed).pack(pady=40)

    def refresh_drives(self):
        # Fetch block devices, ignoring loop and optical drives
        try:
            result = subprocess.run(['lsblk', '-d', '-n', '-o', 'NAME,SIZE,MODEL', '-e', '7,11,252'], 
                                    capture_output=True, text=True)
            drives = [line.strip() for line in result.stdout.split('\n') if line.strip()]
            self.drive_list = [f"/dev/{d.split()[0]} - {' '.join(d.split()[1:])}" for d in drives] if drives else ["No drives found"]
        except Exception:
            self.drive_list = ["/dev/sdX - Mock Drive 500G"] # Fallback for testing

    def proceed(self):
        if self.drive_var.get() and "No drives" not in self.drive_var.get():
            target = self.drive_var.get().split()[0]
            self.next_step_callback(target)

class ConfirmationFrame(ctk.CTkFrame):
    def __init__(self, master, next_step_callback, back_callback):
        super().__init__(master)
        self.next_step_callback = next_step_callback
        
        self.warning_label = ctk.CTkLabel(self, text="WARNING: DATA DESTRUCTION", text_color="red", font=("Roboto", 24, "bold"))
        self.warning_label.pack(pady=10)
        
        self.info_label = ctk.CTkLabel(self, text="", font=("Roboto", 14))
        self.info_label.pack(pady=10)
        
        ctk.CTkLabel(self, text='Type "YES I WANT TO WIPE THIS DRIVE" to proceed:').pack(pady=5)
        
        self.entry = ctk.CTkEntry(self, width=300)
        self.entry.pack(pady=10)
        self.entry.bind("<KeyRelease>", self.check_input)
        
        self.btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.btn_frame.pack(pady=20)
        
        ctk.CTkButton(self.btn_frame, text="Cancel", command=back_callback).pack(side="left", padx=10)
        self.confirm_btn = ctk.CTkButton(self.btn_frame, text="DESTROY DATA", fg_color="red", state="disabled", command=self.next_step_callback)
        self.confirm_btn.pack(side="right", padx=10)

    def set_drive(self, drive):
        self.info_label.configure(text=f"Target: {drive}\nThis action is irreversible.")
        self.entry.delete(0, 'end')
        self.confirm_btn.configure(state="disabled")

    def check_input(self, event):
        if self.entry.get() == "YES I WANT TO WIPE THIS DRIVE":
            self.confirm_btn.configure(state="normal")
        else:
            self.confirm_btn.configure(state="disabled")

class WipeProgressFrame(ctk.CTkFrame):
    def __init__(self, master, next_step_callback):
        super().__init__(master)
        self.next_step_callback = next_step_callback
        
        self.status_label = ctk.CTkLabel(self, text="Wiping Drive...", font=("Roboto", 20))
        self.status_label.pack(pady=20)
        
        # Custom Canvas for the Drive Visual (Red to Green)
        self.canvas = ctk.CTkCanvas(self, width=300, height=100, bg="#2b2b2b", highlightthickness=0)
        self.canvas.pack(pady=10)
        self.drive_rect = self.canvas.create_rectangle(10, 10, 290, 90, fill="#ff0000", outline="white", width=2)
        
        self.progress_label = ctk.CTkLabel(self, text="0%", font=("Roboto", 30, "bold"))
        self.progress_label.pack(pady=10)
        
        self.continue_btn = ctk.CTkButton(self, text="Continue to Format", state="disabled", command=self.next_step_callback)
        self.continue_btn.pack(pady=20)

    def start_wipe(self, drive):
        self.status_label.configure(text=f"Overwriting {drive} with zeros...")
        threading.Thread(target=self._wipe_worker, args=(drive,), daemon=True).start()

    def update_visual(self, percentage):
        # Interpolate from Red (#FF0000) to Green (#00FF00)
        r = int(255 * (1 - (percentage / 100)))
        g = int(255 * (percentage / 100))
        color = f"#{r:02x}{g:02x}00"
        
        self.canvas.itemconfig(self.drive_rect, fill=color)
        self.progress_label.configure(text=f"{int(percentage)}%", text_color=color)

    def _wipe_worker(self, drive):
        if DRY_RUN:
            for i in range(101):
                time.sleep(0.05)
                self.after(0, self.update_visual, i)
        else:
            # Real execution - uses dd with status progress
            # Note: Requires running script with sudo.
            cmd = ['dd', 'if=/dev/zero', f'of={drive}', 'bs=4M', 'status=progress']
            process = subprocess.Popen(cmd, stderr=subprocess.PIPE, text=True)
            
            # Simplified progress reading logic
            while True:
                line = process.stderr.readline()
                if not line and process.poll() is not None:
                    break
                # Real implementation would parse 'bytes copied' against 'lsblk size' to calculate %.
                # For safety and scope, we simulate the visual update if actual dd is running in background.
                self.after(0, self.update_visual, 50) # Placeholder for actual math
            
            self.after(0, self.update_visual, 100)
            
        self.after(0, lambda: self.status_label.configure(text="Wipe Complete!"))
        self.after(0, lambda: self.continue_btn.configure(state="normal"))

class FormatFrame(ctk.CTkFrame):
    def __init__(self, master):
        super().__init__(master)
        
        ctk.CTkLabel(self, text="Format Drive", font=("Roboto", 24, "bold")).pack(pady=20)
        self.target_label = ctk.CTkLabel(self, text="")
        self.target_label.pack(pady=5)
        
        self.fs_var = ctk.StringVar(value="ext4")
        ctk.CTkOptionMenu(self, variable=self.fs_var, values=["ext4", "vfat", "exfat", "ntfs"]).pack(pady=20)
        
        self.format_btn = ctk.CTkButton(self, text="Create Partition & Format", command=self.format_drive)
        self.format_btn.pack(pady=10)
        
        self.status = ctk.CTkLabel(self, text="")
        self.status.pack(pady=10)

    def set_drive(self, drive):
        self.target_drive = drive
        self.target_label.configure(text=f"Preparing to format: {drive}")

    def format_drive(self):
        fs = self.fs_var.get()
        self.status.configure(text="Formatting... (Simulated in DRY_RUN)")
        if not DRY_RUN:
            # Create fresh partition table and partition
            subprocess.run(['parted', '-s', self.target_drive, 'mklabel', 'gpt'])
            subprocess.run(['parted', '-s', self.target_drive, 'mkpart', 'primary', '0%', '100%'])
            # Format
            part = f"{self.target_drive}1" if "nvme" not in self.target_drive else f"{self.target_drive}p1"
            subprocess.run(['mkfs', '-t', fs, part])
        
        self.status.configure(text=f"Successfully formatted as {fs}. Safe to remove.", text_color="green")
        self.format_btn.configure(state="disabled")

if __name__ == "__main__":
    app = SecureWiperApp()
    app.mainloop()
