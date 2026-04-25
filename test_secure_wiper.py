import unittest
from unittest.mock import patch, MagicMock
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

    @patch('secure_wiper.subprocess.Popen')
    @patch('secure_wiper.subprocess.run')
    def test_wipe_progress_parsing(self, mock_run, mock_popen):
        """Ensure wipe progress parses dd stderr correctly."""
        # Mock lsblk size output
        mock_run.return_value.stdout = "1000\n" 
        
        # Mock dd stderr output
        mock_process = MagicMock()
        mock_process.stderr.read.side_effect = [
            b"250 bytes copied\r",
            b"500 bytes copied\r",
            b"1000 bytes copied\r",
            b""
        ]
        mock_process.poll.return_value = 0
        mock_popen.return_value = mock_process
        
        import secure_wiper
        secure_wiper.DRY_RUN = False
        
        frame = self.app.wipe_frame
        with patch.object(frame, 'after') as mock_after:
            frame._wipe_worker("/dev/mock")
            
            # Should have called after(0, update_visual, percentage)
            mock_after.assert_any_call(0, frame.update_visual, 25.0)
            mock_after.assert_any_call(0, frame.update_visual, 50.0)
            mock_after.assert_any_call(0, frame.update_visual, 100.0)

    @patch('secure_wiper.os.path.exists')
    @patch('secure_wiper.time.sleep')
    @patch('secure_wiper.subprocess.run')
    def test_format_drive_worker(self, mock_run, mock_sleep, mock_exists):
        """Ensure the format worker calls parted and mkfs correctly."""
        import secure_wiper
        secure_wiper.DRY_RUN = False
        
        # Configure mock run to always return success
        mock_process = MagicMock()
        mock_process.returncode = 0
        mock_run.return_value = mock_process
        mock_exists.return_value = True
        
        frame = self.app.format_frame
        frame.set_drive("/dev/mock")
        
        with patch.object(frame, 'after') as mock_after:
            frame._format_worker("ext4")
            
            # Check parted mklabel
            mock_run.assert_any_call(['parted', '-s', '/dev/mock', 'mklabel', 'gpt'], capture_output=True, text=True)
            # Check parted mkpart
            mock_run.assert_any_call(['parted', '-a', 'opt', '-s', '/dev/mock', 'mkpart', 'primary', '0%', '100%'], capture_output=True, text=True)
            # Check mkfs
            mock_run.assert_any_call(['mkfs', '-t', 'ext4', '/dev/mock1'], capture_output=True, text=True)
            
            self.assertTrue(mock_after.called)

if __name__ == '__main__':
    unittest.main()
