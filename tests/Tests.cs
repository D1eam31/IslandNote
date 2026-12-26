using System;
using System.IO;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Documents;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

namespace IslandNote
{
    public static class Tests
    {
        [STAThread]
        public static void Main()
        {
            LinkTests.Run();
            StorageTests.Run();
            Console.WriteLine("PASS link parser and storage");
            using (var stream = typeof(Tests).Assembly.GetManifestResourceStream("Island.xaml")
                ?? File.OpenRead(Path.GetFullPath("src/Island.xaml")))
                Island.CheckWindow(stream);
            Console.WriteLine("PASS WPF edge dwell, pass-through, editing, links, pin, hide, scroll, settings and restart");
        }
    }

    internal sealed partial class Island
    {
        static void Expect(bool condition, string reason)
        {
            if (!condition) throw new Exception("Window: " + reason);
        }

        static void Pump(int ms)
        {
            var frame = new DispatcherFrame();
            var timer = Timer(ms);
            timer.Tick += delegate { timer.Stop(); frame.Continue = false; };
            timer.Start();
            Dispatcher.PushFrame(frame);
        }

        void Snapshot(string path)
        {
            UpdateLayout();
            var image = new RenderTargetBitmap((int)Width * 2, (int)Height * 2, 192, 192, PixelFormats.Pbgra32);
            image.Render(root);
            var encoder = new PngBitmapEncoder();
            encoder.Frames.Add(BitmapFrame.Create(image));
            using (var file = File.Create(path)) encoder.Save(file);
        }

        void ClickButton(string name)
        {
            Btn(name).RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        }

        void InteractWithSettings(Action<DisplayDialog> interact)
        {
            Exception failure = null;
            Dispatcher.BeginInvoke(DispatcherPriority.ApplicationIdle, new Action(delegate {
                var dialog = OwnedWindows.OfType<DisplayDialog>().Single();
                try { interact(dialog); }
                catch (Exception ex) { failure = ex; }
                finally { if (dialog.IsVisible) dialog.Close(); }
            }));
            ShowSettings();
            if (failure != null) throw failure;
        }

        void CheckSettings(string folder)
        {
            string config = Path.Combine(folder, "settings.json");
            string notes = Path.Combine(folder, "notes.json");
            byte[] original = File.ReadAllBytes(notes);
            Expect(store.LoadSettings(.75).Position == 75, "legacy position migration");
            Rect area = new Rect(-30000, -30000, 1360, 800);
            workArea = delegate { return area; };
            InteractWithSettings(delegate(DisplayDialog dialog) {
                dialog.position.Value = 0;
                dialog.width.Value = 550;
                dialog.height.Value = 430;
                dialog.hoverMs.Value = 750;
                Expect(Left == area.Left && Width == 550 && Height == 430, "live preview");
                Expect(OverCapsule(new Point(0, 0), EdgeHeight), "left edge trigger");
                Expect(hover.Interval.TotalMilliseconds == 750, "live hover");
                dialog.cancel.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            });
            Expect(preferences.Position == 50 && Width == 466 && Height == 365 &&
                hover.Interval.TotalMilliseconds == 400 && !File.Exists(config), "cancel rollback");
            InteractWithSettings(delegate(DisplayDialog dialog) {
                dialog.width.Value = 360;
                dialog.height.Value = 250;
                dialog.reset.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                Expect(Width == 466 && Height == 365, "restore defaults");
                dialog.position.Value = 100;
                dialog.width.Value = 600;
                dialog.height.Value = 400;
                dialog.hoverMs.Value = 150;
                dialog.save.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            });
            var saved = new Storage(folder).LoadSettings(.1);
            Expect(saved.Position == 100 && saved.Width == 600 && saved.Height == 400 &&
                   saved.HoverMs == 150 && Left + Width == area.Right, "settings saved");
            Expect(OverCapsule(new Point(Width - 1, 1), EdgeHeight) &&
                   !OverCapsule(new Point(Width / 2, 1), EdgeHeight), "right edge trigger");
            Expect(original.SequenceEqual(File.ReadAllBytes(notes)), "settings do not rewrite notes");
            SetPin(false);
            Collapse();
            var right = new Point(Width - 1, 1);
            cursorPosition = delegate { return right; };
            Pump(95);
            Expect(mini.IsVisible && Math.Abs(anchor.X - (Width - SmallWidth) / 2) < 1, "right preview");
            Pump(170);
            Expect(expanded, "custom hover applied");
            area = new Rect(-30000, -30000, 480, 325);
            PositionWindow();
            Expect(Width == 480 && Height == 325, "work area clamping");
            CenterIsland();
            Expect(store.LoadSettings(0).Position == 50, "center persists");
            File.WriteAllText(config, "{");
            Expect(store.LoadSettings(.65).Position == 65, "invalid settings recover");
        }

        internal static void CheckWindow(Stream layout)
        {
            string folder = Path.GetFullPath(Path.Combine("work", "ui-" + Guid.NewGuid().ToString("N")));
            var storage = new Storage(folder);
            Uri launched = null;
            var w = new Island(storage, layout, delegate(Uri u) { launched = u; });
            try
            {
                w.Left = -30000;
                w.Top = -30000;
                w.Topmost = false;
                w.Show();
                Pump(90);
                Expect(!w.IsVisible && !w.expanded, "initial window is fully hidden");
                Point outside = new Point(-10, -10), edge = new Point(w.Width / 2, 1);
                Point cursor = new Point(w.Width / 2, 10);
                w.cursorPosition = delegate { return cursor; };
                Pump(85);
                Expect(!w.IsVisible, "only the top edge reveals the preview");
                cursor = edge;
                Pump(100);
                Expect(w.mini.IsVisible && !w.expanded, "preview at the edge");
                IntPtr hwnd = new System.Windows.Interop.WindowInteropHelper(w).Handle;
                Expect((GetStyle(hwnd, ExtendedStyle) & TransparentStyle) != 0, "preview passes clicks through");
                w.Snapshot("work/mini.png");
                cursor = outside;
                Pump(400);
                Expect(!w.IsVisible && !w.expanded, "quick pass cancels the dwell");
                cursor = edge;
                Pump(140);
                cursor = new Point(w.Width / 2, 24);
                Pump(90);
                Expect(w.mini.IsVisible && !w.expanded, "shorter than dwell");
                Pump(375);
                Expect((GetStyle(hwnd, ExtendedStyle) & TransparentStyle) == 0, "expanded panel accepts clicks");
                Expect(w.panel.IsVisible && w.Btn("Paste").IsVisible, "empty state");
                w.Snapshot("work/empty.png");
                w.ClickButton("Pin");
                Expect(w.pinned, "pin");
                w.ClickButton("Edit");
                w.titleEdit.Text = "阅读清单";
                w.editor.Text = "本周读书会 · 周五 15:00\r\n\r\n1. 读完第二章，标出需要讨论的段落。\r\n" +
                    "2. 整理笔记，带上两个问题。\r\n\r\n在线资料：https://example.org/notes?q=1&v=2。\r\n" +
                    "补充阅读：www.example.org/library";
                w.ClickButton("Edit");
                Pump(120);
                Expect(w.links == 2 && !w.editing && !w.dirty, "save and detect hyperlinks");
                w.Snapshot("work/preview.png");
                var p = (Paragraph)w.reader.Document.Blocks.FirstBlock;
                var link = p.Inlines.OfType<Hyperlink>().First();
                link.RaiseEvent(new RoutedEventArgs(Hyperlink.ClickEvent));
                Expect(launched != null && launched.AbsoluteUri == "https://example.org/notes?q=1&v=2", "web target");
                w.ClickButton("New");
                w.titleEdit.Text = "长文";
                w.editor.Text = String.Join("\r\n", Enumerable.Range(1, 200).Select(i => "第 " + i + " 行"));
                w.ClickButton("Edit");
                Pump(140);
                w.reader.ScrollToVerticalOffset(400);
                Pump(160);
                double position = w.Current.Offset;
                Expect(position > 350, "scroll position " + position);
                w.ClickButton("Prev");
                Expect(w.links == 2 && w.Current.Title == "阅读清单", "previous note");
                w.ClickButton("Next");
                Pump(140);
                Expect(Math.Abs(w.reader.VerticalOffset - position) < 2, "scroll on switching");
                cursor = outside;
                Pump(410);
                Expect(w.expanded, "stay open when pinned");
                w.ClickButton("Pin");
                w.menuOpen = true;
                Pump(410);
                Expect(w.expanded, "retain while menu is open");
                w.menuOpen = false;
                Pump(470);
                Expect(!w.expanded && !w.IsVisible, "hide after pointer leaves");
                w.Reveal();
                Pump(270);
                Expect(w.IsVisible && w.expanded && w.pinned, "tray reveals and pins");
                Expect(Math.Abs(w.reader.VerticalOffset - position) < 2, "scroll on reopen");
                w.Flush();
                var copy = new Storage(folder).Load();
                Expect(copy.Notes.Count == 2 && copy.Selected == 1 && copy.Notes[1].Offset > 350, "persisted note");
                w.CheckSettings(folder);
            }
            finally
            {
                w.Close();
                foreach (var file in Directory.GetFiles(folder)) File.Delete(file);
                Directory.Delete(folder);
            }
        }
    }
}
