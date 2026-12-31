using System;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;
using ToolTipIcon = System.Windows.Forms.ToolTipIcon;

namespace IslandNote
{
    internal sealed partial class Island
    {
        const int ClipId = 0x494e, WmHotkey = 0x0312, VkV = 0x56;
        const int ModAlt = 1, ModControl = 2, ModNoRepeat = 0x4000;
        [DllImport("user32.dll")]
        static extern bool RegisterHotKey(IntPtr hwnd, int id, int modifiers, int key);
        [DllImport("user32.dll")]
        static extern bool UnregisterHotKey(IntPtr hwnd, int id);

        HwndSource keySource;
        bool registered;
        Func<IntPtr, int, int, int, bool> registerKey = RegisterHotKey;
        Func<IntPtr, int, bool> unregisterKey = UnregisterHotKey;
        Func<string> clipboardText = delegate { return Clipboard.GetText(TextDataFormat.UnicodeText); };
        void SetupHotkey()
        {
            keySource = HwndSource.FromHwnd(new WindowInteropHelper(this).Handle);
            keySource.AddHook(HotkeyMessage);
            ApplyHotkey();
            Closed += delegate {
                if (!keySource.IsDisposed)
                {
                    if (registered) unregisterKey(keySource.Handle, ClipId);
                    keySource.RemoveHook(HotkeyMessage);
                }
                registered = false;
            };
        }

        string HotkeyStatus
        {
            get {
                if (preferences.Hotkey == "off") return "已关闭";
                return preferences.Hotkey + (registered ? "" : " 不可用");
            }
        }

        void ApplyHotkey()
        {
            if (registered) unregisterKey(keySource.Handle, ClipId);
            registered = preferences.Hotkey != "off" && registerKey(keySource.Handle, ClipId, ModNoRepeat | KeyModifiers, VkV);
            if (tray != null) tray.Text = "便签岛 · 全局快捷键 " + HotkeyStatus;
            if (!registered && preferences.Hotkey != "off")
                ReportCapture(HotkeyStatus + "，可能已被占用。请在「…」→「全局快捷键」重试或改用其他组合。", true);
        }

        MenuItem HotkeyMenu()
        {
            var menu = new MenuItem { Header = "全局快捷键    " + HotkeyStatus };
            menu.Items.Add(new MenuItem { Header = "按下时从剪贴板新建便签", IsEnabled = false });
            foreach (string key in new[] { "Alt+V", "Ctrl+Alt+V", "off" })
            {
                var item = new MenuItem {
                    Header = key == "off" ? "关闭" : key + (!registered && preferences.Hotkey == key ? "  ·  重试" : ""),
                    IsChecked = preferences.Hotkey == key
                };
                item.Click += delegate {
                    string prior = preferences.Hotkey;
                    preferences.Hotkey = key;
                    try { store.SaveSettings(preferences); }
                    catch (Exception) {
                        preferences.Hotkey = prior;
                        Toast("快捷键设置保存失败");
                        return;
                    }
                    ApplyHotkey();
                    if (registered || key == "off") Toast("全局快捷键 " + HotkeyStatus);
                };
                menu.Items.Add(item);
            }
            return menu;
        }

        int KeyModifiers { get { return ModAlt | (preferences.Hotkey == "Ctrl+Alt+V" ? ModControl : 0); } }

        IntPtr HotkeyMessage(IntPtr hwnd, int message, IntPtr id, IntPtr detail, ref bool handled)
        {
            // Ignore messages queued before the user switched or disabled the shortcut.
            if (message == WmHotkey && id == new IntPtr(ClipId) && registered &&
                (detail.ToInt64() & ~ModNoRepeat) == ((VkV << 16) | KeyModifiers))
            {
                handled = true;
                CaptureText(clipboardText);
            }
            return IntPtr.Zero;
        }

        void CaptureText(Func<string> readOnce)
        {
            string text;
            try { text = readOnce(); }
            catch (Exception) { ReportCapture("暂时无法读取剪贴板", true); return; }
            if (String.IsNullOrWhiteSpace(text)) { ReportCapture("请先复制文字", true); return; }
            // The global shortcut always appends, including when the first note is blank.
            book.Notes.Add(new Note { Title = "便签 " + (book.Notes.Count + 1), Body = text });
            if (ProtectedInteraction)
            {
                Headings();
                Changed();
                Flush();
                if (searching) FilterNotes();
            }
            else SelectNote(book.Notes.Count - 1);
            ReportCapture(saveError ? "新便签尚未保存，请检查磁盘" : "已保存第 " + book.Notes.Count + " 条便签", saveError);
        }

        void ReportCapture(string message, bool warning)
        {
            Toast(message);
            if (tray != null && (warning || !expanded || searching) && (warning || !suppressed))
                tray.ShowBalloonTip(1700, "便签岛", message, warning ? ToolTipIcon.Warning : ToolTipIcon.Info);
        }
    }
}
