import customtkinter as ctk
import subprocess
import threading
import time
import re
import os
from PIL import Image, ImageChops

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
        self.geometry("800x600")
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
        
        ctk.CTkButton(self, text="Proceed", fg_color="#4285F4", hover_color="#2b65c2", 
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
        self.confirm_btn = ctk.CTkButton(self.btn_frame, text="DESTROY DATA", fg_color="#EA4335", hover_color="#c43224", state="disabled", command=self.next_step_callback)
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
        
        self.status_label = ctk.CTkLabel(self, text="Wiping Drive...", font=("Roboto", 24))
        self.status_label.pack(pady=20)
        
        # Load the base image
        base_dir = os.path.dirname(os.path.abspath(__file__))
        img_path = os.path.join(base_dir, 'hdd_icon.png')
        try:
            self.base_hdd_img = Image.open(img_path).convert("RGBA")
            self.base_hdd_img = self.base_hdd_img.resize((200, 200))
        except FileNotFoundError:
            self.base_hdd_img = Image.new('RGBA', (200, 200), (128, 128, 128, 255))

        self.image_label = ctk.CTkLabel(self, text="")
        self.image_label.pack(pady=10)
        
        self.progress_label = ctk.CTkLabel(self, text="0%", font=("Roboto", 36, "bold"))
        self.progress_label.pack(pady=10)
        
        self.continue_btn = ctk.CTkButton(self, text="Continue to Format", state="disabled", 
                                          command=self.next_step_callback, fg_color="#4285F4", hover_color="#2b65c2")
        self.continue_btn.pack(pady=20)
        
        self.update_visual(0)

    def start_wipe(self, drive):
        self.status_label.configure(text=f"Overwriting {drive} with zeros...")
        threading.Thread(target=self._wipe_worker, args=(drive,), daemon=True).start()

    def update_visual(self, percentage):
        # Interpolate from Red (#EA4335) to Green (#34A853)
        # Red: 234, 67, 53 -> Green: 52, 168, 83
        r = int(234 + (percentage / 100) * (52 - 234))
        g = int(67 + (percentage / 100) * (168 - 67))
        b = int(53 + (percentage / 100) * (83 - 53))
        color_hex = f"#{r:02x}{g:02x}{b:02x}"
        
        # Colorize the image preserving alpha
        color_layer = Image.new('RGBA', self.base_hdd_img.size, (r, g, b, 255))
        tinted_img = ImageChops.multiply(self.base_hdd_img.convert("RGB"), color_layer.convert("RGB"))
        tinted_img.putalpha(self.base_hdd_img.split()[3])
        
        ctk_img = ctk.CTkImage(light_image=tinted_img, dark_image=tinted_img, size=(200, 200))
        self.image_label.configure(image=ctk_img)
        self.progress_label.configure(text=f"{int(percentage)}%", text_color=color_hex)

    def _wipe_worker(self, drive):
        if DRY_RUN:
            for i in range(101):
                time.sleep(0.05)
                self.after(0, self.update_visual, i)
        else:
            # Get total bytes
            total_bytes = 1
            try:
                res = subprocess.run(['lsblk', '-b', '-d', '-n', '-o', 'SIZE', drive], capture_output=True, text=True)
                total_bytes = int(res.stdout.strip())
            except Exception:
                pass
                
            cmd = ['dd', 'if=/dev/zero', f'of={drive}', 'bs=4M', 'status=progress', 'conv=fsync']
            process = subprocess.Popen(cmd, stderr=subprocess.PIPE, bufsize=0)
            
            buffer = b""
            while True:
                chunk = process.stderr.read(1024)
                if not chunk and process.poll() is not None:
                    break
                if chunk:
                    buffer += chunk
                    while b'\r' in buffer or b'\n' in buffer:
                        r_idx = buffer.find(b'\r')
                        n_idx = buffer.find(b'\n')
                        if r_idx == -1: idx = n_idx
                        elif n_idx == -1: idx = r_idx
                        else: idx = min(r_idx, n_idx)
                        
                        line = buffer[:idx].decode('utf-8', errors='replace')
                        buffer = buffer[idx+1:]
                        
                        match = re.search(r'(\d+)\s+bytes', line)
                        if match and total_bytes > 1:
                            copied = int(match.group(1))
                            pct = min(100, (copied / total_bytes) * 100)
                            self.after(0, self.update_visual, pct)
                            if pct >= 99:
                                self.after(0, lambda: self.status_label.configure(text="Syncing data to disk... Please wait."))
            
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
        
        self.format_btn = ctk.CTkButton(self, text="Create Partition & Format", fg_color="#4285F4", hover_color="#2b65c2", command=self.format_drive)
        self.format_btn.pack(pady=10)
        
        self.status = ctk.CTkLabel(self, text="")
        self.status.pack(pady=10)

    def set_drive(self, drive):
        self.target_drive = drive
        self.target_label.configure(text=f"Preparing to format: {drive}")

    def format_drive(self):
        fs = self.fs_var.get()
        self.status.configure(text="Formatting... This may take a moment.")
        self.format_btn.configure(state="disabled")
        threading.Thread(target=self._format_worker, args=(fs,), daemon=True).start()
        
    def _format_worker(self, fs):
        if not DRY_RUN:
            self.after(0, lambda: self.status.configure(text="Unmounting old partitions..."))
            import glob
            for p in glob.glob(f"{self.target_drive}*"):
                subprocess.run(['umount', p], capture_output=True)
            
            subprocess.run(['partprobe', self.target_drive], capture_output=True)
            subprocess.run(['udevadm', 'settle'])
                
            self.after(0, lambda: self.status.configure(text="Creating partition table..."))
            # Create fresh partition table and partition
            res_label = subprocess.run(['parted', '-s', self.target_drive, 'mklabel', 'gpt'], capture_output=True, text=True)
            if res_label.returncode != 0:
                time.sleep(1)
                res_label = subprocess.run(['parted', '-s', self.target_drive, 'mklabel', 'gpt'], capture_output=True, text=True)
                if res_label.returncode != 0:
                    self.after(0, lambda: self.status.configure(text=f"Error: {res_label.stderr.strip()}", text_color="#EA4335"))
                    self.after(0, lambda: self.format_btn.configure(state="normal"))
                    return
                
            subprocess.run(['udevadm', 'settle'])
            
            self.after(0, lambda: self.status.configure(text="Creating partition..."))
            res_part = subprocess.run(['parted', '-a', 'opt', '-s', self.target_drive, 'mkpart', 'primary', '0%', '100%'], capture_output=True, text=True)
            if res_part.returncode != 0:
                self.after(0, lambda: self.status.configure(text=f"Error: {res_part.stderr.strip()}", text_color="#EA4335"))
                self.after(0, lambda: self.format_btn.configure(state="normal"))
                return
                
            subprocess.run(['partprobe', self.target_drive], capture_output=True)
            subprocess.run(['udevadm', 'settle'])
            
            # Format
            self.after(0, lambda: self.status.configure(text=f"Formatting as {fs}..."))
            part = f"{self.target_drive}1" if "nvme" not in self.target_drive else f"{self.target_drive}p1"
            
            # Give the OS a final moment to register the device node
            if not os.path.exists(part):
                time.sleep(2)
                
            # If mkfs still fails due to udev probing, we can try multiple times.
            res_fs = None
            for _ in range(3):
                res_fs = subprocess.run(['mkfs', '-t', fs, part], capture_output=True, text=True)
                if res_fs.returncode == 0:
                    break
                time.sleep(1)

            if res_fs and res_fs.returncode != 0:
                err = res_fs.stderr.strip() or res_fs.stdout.strip()
                self.after(0, lambda: self.status.configure(text=f"Format failed: {err}", text_color="#EA4335"))
                self.after(0, lambda: self.format_btn.configure(state="normal"))
                return
        
        self.after(0, lambda: self.status.configure(text=f"Successfully formatted as {fs}. Safe to remove.", text_color="#34A853"))
        self.after(0, lambda: self.format_btn.configure(state="normal"))

if __name__ == "__main__":
    app = SecureWiperApp()
    app.mainloop()
