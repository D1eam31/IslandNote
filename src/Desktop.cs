using Microsoft.Win32;
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Media;
using Forms = System.Windows.Forms;

[assembly: AssemblyTitle("便签岛 · IslandNote")]
[assembly: AssemblyDescription("悬停即可阅读的本地桌面便签")]
[assembly: AssemblyVersion("1.0.0.0")]
[assembly: AssemblyFileVersion("1.0.0.0")]
[assembly: AssemblyProduct("IslandNote")]

namespace IslandNote
{
    internal static class Desktop
    {
        static void LaunchWeb(Uri uri)
        {
            if (!uri.IsAbsoluteUri || (uri.Scheme != "https" && uri.Scheme != "http")) return;
            Process.Start(new ProcessStartInfo(uri.AbsoluteUri) { UseShellExecute = true });
        }

        [STAThread]
        public static void Main()
        {
            bool first;
            using (var signal = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\IslandNote.1.Show", out first))
            {
                if (!first) { signal.Set(); return; }
                try
                {
                    var app = new Application();
                    var store = new Storage(Path.Combine(Environment.GetFolderPath(
                        Environment.SpecialFolder.LocalApplicationData), "IslandNote"));
                    Island island;
                    using (var stream = typeof(Desktop).Assembly.GetManifestResourceStream("Island.xaml"))
                        island = new Island(store, stream, LaunchWeb);
                    if (store.RecoveryPath != null)
                        MessageBox.Show("已从上一版备份恢复。原文件位置\n" + store.RecoveryPath, "便签岛");
                    app.SessionEnding += delegate { island.Flush(); };
                    var waiter = ThreadPool.RegisterWaitForSingleObject(signal, delegate {
                        island.Dispatcher.BeginInvoke(new Action(island.Reveal));
                    }, null, Timeout.Infinite, false);
                    try
                    {
                        island.SetupTray();
                        app.Run(island);
                    }
                    finally { waiter.Unregister(null); island.DisposeTray(); }
                }
                catch (Exception e)
                {
                    MessageBox.Show("便签岛遇到了问题。\n" + e.GetBaseException().Message,
                        "IslandNote", MessageBoxButton.OK, MessageBoxImage.Warning);
                }
            }
        }
    }

    internal sealed partial class Island
    {
        const string StartupKey = @"Software\Microsoft\Windows\CurrentVersion\Run";
        Forms.NotifyIcon tray;
        System.Drawing.Icon icon;
        static string ExePath { get { return typeof(Desktop).Assembly.Location; } }

        static bool AutoStart()
        {
            try
            {
                using (var key = Registry.CurrentUser.OpenSubKey(StartupKey))
                    return key != null && (key.GetValue("IslandNote") as string) == "\"" + ExePath + "\"";
            }
            catch (Exception) { return false; }
        }

        void ToggleStartup()
        {
            try
            {
                bool wasOn = AutoStart();
                using (var key = Registry.CurrentUser.CreateSubKey(StartupKey))
                {
                    if (wasOn) key.DeleteValue("IslandNote", false);
                    else key.SetValue("IslandNote", "\"" + ExePath + "\"");
                }
                Toast(wasOn ? "已关闭开机启动" : "已开启开机启动");
            }
            catch (Exception) { Toast("无法更改开机启动"); }
        }

        void DisposeMenu(object sender, RoutedEventArgs e)
        {
            menuOpen = false;
            ScheduleClose();
        }

        ContextMenu PopupAt(Button owner)
        {
            var menu = new ContextMenu { PlacementTarget = owner, Placement = PlacementMode.Bottom,
                FontFamily = new FontFamily("Microsoft YaHei UI"), FontSize = 13, MinWidth = 155 };
            menu.Closed += DisposeMenu;
            menuOpen = true;
            return menu;
        }

        static void Option(ContextMenu menu, string text, Action click, bool check = false)
        {
            var item = new MenuItem { Header = new TextBlock { Text = text, MaxWidth = 260,
                TextTrimming = TextTrimming.CharacterEllipsis }, IsChecked = check, Padding = new Thickness(5,6,14,6) };
            item.Click += delegate { click(); };
            menu.Items.Add(item);
        }

        void ShowList()
        {
            var menu = PopupAt(Btn("Index"));
            for (int i = 0; i < book.Notes.Count; i++)
            {
                int index = i;
                Option(menu, Caption(book.Notes[i]), delegate { SelectNote(index); }, index == book.Selected);
            }
            menu.IsOpen = true;
        }

        void ShowTools()
        {
            var menu = PopupAt(Btn("More"));
            Option(menu, "显示设置…", ShowSettings);
            menu.Items.Add(new Separator());
            Option(menu, "重命名", delegate { Edit(true); });
            Option(menu, "从剪贴板新建", PasteNote);
            Option(menu, "删除当前便签…", DeleteNote);
            menu.Items.Add(new Separator());
            Option(menu, "恢复居中", CenterIsland);
            Option(menu, "开机启动", ToggleStartup, AutoStart());
            Option(menu, "退出便签岛", Close);
            menu.IsOpen = true;
        }

        public void SetupTray()
        {
            icon = System.Drawing.Icon.ExtractAssociatedIcon(ExePath);
            var menu = new Forms.ContextMenuStrip();
            menu.Items.Add("展开并固定", null, delegate { Reveal(); });
            menu.Items.Add("显示设置…", null, delegate { Expand(); ShowSettings(); });
            menu.Items.Add("新建便签", null, delegate { Reveal(); NewNote(); });
            menu.Items.Add("恢复居中", null, delegate { CenterIsland(); });
            menu.Items.Add(new Forms.ToolStripSeparator());
            menu.Items.Add("退出便签岛", null, delegate { Close(); });
            tray = new Forms.NotifyIcon { Text = "便签岛 · IslandNote", Icon = icon, ContextMenuStrip = menu, Visible = true };
            tray.MouseClick += delegate(object s, Forms.MouseEventArgs e) {
                if (e.Button == Forms.MouseButtons.Left) Reveal();
            };
        }

        public void DisposeTray()
        {
            if (tray != null) {
                tray.Visible = false;
                tray.ContextMenuStrip.Dispose();
                tray.Dispose();
                tray = null;
            }
            if (icon != null) { icon.Dispose(); icon = null; }
        }
    }
}
