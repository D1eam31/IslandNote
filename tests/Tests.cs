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
            Console.WriteLine("PASS WPF edge dwell, pass-through, editing, links, pin, hide, scroll and restart");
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
                Pump(300);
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
