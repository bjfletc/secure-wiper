import unittest
from unittest.mock import patch
import tkinter as tk
from secure_wiper import SecureWiperApp

class TestSecureWiperApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Prevent the actual mainloop from running during tests
        cls.app = SecureWiperApp()
        cls.app.update()

    def test_confirmation_logic(self):
        """Test that the Destroy button only activates on exact phrase."""
        frame = self.app.confirmation_frame
        frame.set_drive("/dev/mock_drive")
        
        # State should be disabled initially
        self.assertEqual(frame.confirm_btn.cget("state"), "disabled")
        
        # Incorrect input
        frame.entry.insert(0, "yes i want to wipe")
        frame.check_input(None)
        self.assertEqual(frame.confirm_btn.cget("state"), "disabled")
        
        # Correct input
        frame.entry.delete(0, tk.END)
        frame.entry.insert(0, "YES I WANT TO WIPE THIS DRIVE")
        frame.check_input(None)
        self.assertEqual(frame.confirm_btn.cget("state"), "normal")

    @patch('secure_wiper.subprocess.run')
    def test_drive_refresh_parsing(self, mock_run):
        """Ensure lsblk stdout is parsed correctly."""
        mock_run.return_value.stdout = "sda 500G Samsung SSD\nsdb 1T WD HDD\n"
        self.app.selection_frame.refresh_drives()
        drives = self.app.selection_frame.drive_list
        self.assertIn("/dev/sda - 500G Samsung SSD", drives)
        self.assertIn("/dev/sdb - 1T WD HDD", drives)

if __name__ == '__main__':
    unittest.main()
