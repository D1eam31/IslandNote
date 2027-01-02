using System;
using System.IO;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Documents;
using System.Windows.Input;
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
            using (var stream = Layout()) Island.CheckMarkdown(stream);
            Console.WriteLine("PASS Markdown rendering, original text and link safety");
            using (var stream = Layout()) Island.CheckWindow(stream);
            using (var stream = Layout()) Island.CheckFeatures(stream);
            Console.WriteLine("PASS WPF fullscreen guard, motion, shortcut capture, search, pins, order, categories and tags");
            Console.WriteLine("PASS WPF four-edge docking, side hints, dwell, pass-through, editing, links, pin, scroll, settings and restart");
        }

        internal static Stream Layout()
        {
            return typeof(Tests).Assembly.GetManifestResourceStream("Island.xaml")
                ?? File.OpenRead(Path.GetFullPath("src/Island.xaml"));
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
            displays = new[] { new DisplayTarget("main", area, area, true) };
            var shell = Get<Border>("Shell");
            Expect(shell.Background is LinearGradientBrush && shell.BorderBrush is LinearGradientBrush, "glass finish");
            var document = reader.Document;
            InteractWithSettings(delegate(DisplayDialog dialog) {
                dialog.position.Value = 0;
                dialog.width.Value = 550;
                dialog.height.Value = 430;
                dialog.hoverMs.Value = 750;
                dialog.leaveMs.Value = 5000;
                Expect(Left == area.Left && Width == 550 && Height == 430, "live preview");
                Expect(OverCapsule(new Point(0, 0), true), "left edge trigger");
                SelectDock(dialog, "bottom");
                Expect(Top + Height == area.Bottom && OverCapsule(new Point(1, Height - 1), true), "bottom edge preview");
                SelectDock(dialog, "right");
                Expect(Left + Width == area.Right && Top == area.Top, "right side preview");
                Expect(hover.Interval.TotalMilliseconds == 750 && leave.Interval.TotalMilliseconds == 5000, "live delays");
                Expect(dialog.leaveMs.IsVisible && !dialog.fontSize.IsVisible, "layout tab");
                dialog.readingTab.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                Expect(!dialog.leaveMs.IsVisible && dialog.fontSize.IsVisible, "reading tab");
                Expect(dialog.blur.IsVisible && dialog.blur.Value == 55, "blur default");
                dialog.blur.Value = 100;
                Expect(preferences.Blur == 100 && shell.Opacity == 1, "live blur preview");
                dialog.blur.Value = 0;
                Expect(preferences.Blur == 0 && !backdrop.Visible, "blur disabled");
                dialog.fontSize.Value = 32;
                dialog.lineGap.Value = 24;
                dialog.transparency.Value = 85;
                Expect(reader.Document == document && document.FontSize == 32 && document.Blocks.FirstBlock.LineHeight == 64,
                    "preview updates reading view in place");
                Expect(editor.FontSize == 32 && TextBlock.GetLineHeight(editor) == 64, "editing style preview");
                Expect(Math.Abs(shell.Background.Opacity - .15) < .001 && shell.Opacity == 1 && panel.Opacity == 1,
                    "only the background becomes transparent");
                dialog.cancel.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            });
            Expect(preferences.Edge == "top" && preferences.Position == 50 && Width == 466 && Height == 365 &&
                hover.Interval.TotalMilliseconds == 400 && leave.Interval.TotalMilliseconds == 300 &&
                document.FontSize == 15 && document.LineHeight == 25 && shell.Background.Opacity == 1 &&
                preferences.Blur == 55 && !File.Exists(config), "cancel rollback");
            InteractWithSettings(delegate(DisplayDialog dialog) {
                dialog.width.Value = 360;
                dialog.height.Value = 250;
                SelectDock(dialog, "left");
                dialog.leaveMs.Value = 0;
                dialog.readingTab.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                dialog.fontSize.Value = 11;
                dialog.lineGap.Value = 0;
                dialog.transparency.Value = 20;
                dialog.blur.Value = 3;
                dialog.reset.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                Expect(preferences.Blur == 55 && dialog.blur.Value == 55, "blur reset");
                Expect(preferences.Edge == "top" && Width == 466 && Height == 365 && leave.Interval.TotalMilliseconds == 300 &&
                    document.FontSize == 15 && document.LineHeight == 25 && shell.Background.Opacity == 1, "restore defaults");
                dialog.fontSize.Value = 20;
                dialog.lineGap.Value = 10;
                dialog.transparency.Value = 45;
                dialog.blur.Value = 72;
                dialog.layoutTab.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                dialog.position.Value = 100;
                dialog.width.Value = 600;
                dialog.height.Value = 400;
                dialog.hoverMs.Value = 150;
                dialog.leaveMs.Value = 600;
                dialog.save.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            });
            var saved = new Storage(folder).LoadSettings(.1);
            Expect(saved.Position == 100 && saved.Width == 600 && saved.Height == 400 &&
                saved.HoverMs == 150 && Left + Width == area.Right && saved.FontSize == 20 && saved.LineGap == 10 &&
                saved.Transparency == 45 && saved.Blur == 72 && saved.LeaveMs == 600, "settings saved");
            Expect(OverCapsule(new Point(Width - 1, 1), true) &&
                   !OverCapsule(new Point(Width / 2, 1), true), "right edge trigger");
            Expect(original.SequenceEqual(File.ReadAllBytes(notes)), "settings do not rewrite notes");
            Edit(false);
            editor.ScrollToHome();
            Pump(120);
            double spacing = editor.GetRectFromCharacterIndex(editor.GetCharacterIndexFromLineIndex(1)).Y -
                editor.GetRectFromCharacterIndex(0).Y;
            Expect(Math.Abs(spacing - saved.LineHeight) < 1, "editor rendered line height " + spacing);
            editor.Select(1, 2);
            InteractWithSettings(delegate(DisplayDialog dialog) {
                dialog.readingTab.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                dialog.fontSize.Value = 24;
                dialog.lineGap.Value = 0;
                Expect(editor.FontSize == 24 && TextBlock.GetLineHeight(editor) == 30, "live typography while editing");
                dialog.cancel.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            });
            Expect(editing && editor.SelectionStart == 1 && editor.SelectionLength == 2 &&
                editor.FontSize == 20 && editor.Text == Current.Body, "preview preserves edits and selection");
            Finish();
            Expect(reader.Document.FontSize == 20 && reader.Document.LineHeight == 35, "new document uses saved style");
            SetPin(false);
            Pump(415);
            Expect(expanded && leave.IsEnabled, "custom delay keeps window open");
            Point cursor = new Point(40, 40);
            cursorPosition = delegate { return cursor; };
            Pump(300);
            Expect(expanded && !leave.IsEnabled, "coming back cancels close");
            cursor = new Point(-10, -10);
            Pump(920);
            Expect(!expanded && !IsVisible, "custom close delay elapsed");
            var right = new Point(Width - 1, 1);
            cursorPosition = delegate { return right; };
            Pump(80);
            Expect(!mini.IsVisible && !expanded, "high-speed arrival pauses before preview");
            Pump(155);
            Expect(mini.IsVisible && Math.Abs(anchor.X - (Width - SmallWidth) / 2) < 1, "right preview");
            Pump(170);
            Expect(expanded, "custom hover applied");
            area = new Rect(-30000, -30000, 480, 325);
            displays = new[] { new DisplayTarget("main", area, area, true) };
            PositionWindow();
            Expect(Width == 480 && Height == 325, "work area clamping");
            SetPin(true);
            InteractWithSettings(delegate(DisplayDialog dialog) {
                Expect(dialog.Height <= area.Height && dialog.Width <= area.Width, "small-screen settings");
                dialog.leaveMs.Value = 0;
                dialog.save.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            });
            cursorPosition = delegate { return new Point(-10, -10); };
            Pump(90);
            Expect(expanded && !leave.IsEnabled, "pin overrides immediate close");
            SetPin(false);
            Pump(65);
            Expect(!expanded, "zero delay starts closing immediately");
            Pump(260);
            Expect(!IsVisible, "collapse animation ended");
            CenterIsland();
            saved = store.LoadSettings(0);
            Expect(saved.Position == 50 && saved.Width == 600 && saved.Height == 400 &&
                saved.FontSize == 20 && saved.LeaveMs == 0, "centering and monitor changes preserve other settings");
            CheckDocking(folder);
            File.WriteAllText(config, "{");
            Expect(store.LoadSettings(.65).Position == 65, "invalid settings recover");
        }

        static void SelectDock(DisplayDialog dialog, string edge)
        {
            dialog.edges.Children.Cast<Button>().Single(button => (string)button.Tag == edge)
                .RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        }

        void CheckDocking(string folder)
        {
            var area = new Rect(-30000, -30000, 1400, 800);
            var primary = new DisplayTarget("main", area, area, true);
            displays = new[] { primary };
            PositionWindow();
            var hwnd = new System.Windows.Interop.WindowInteropHelper(this).Handle;
            var handle = Get<FrameworkElement>("Handle");
            Point cursor = new Point(-10, -10);
            cursorPosition = delegate { return cursor; };
            Reveal();
            Pump(180);
            InteractWithSettings(delegate(DisplayDialog dialog) {
                SelectDock(dialog, "right");
                dialog.position.Value = 75;
                dialog.save.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            });
            Expect(Left + Width == area.Right && Top == area.Top + 300 &&
                new Storage(folder).LoadSettings(.1).Edge == "right", "saved right edge");
            SetPin(false);
            Pump(310);
            Expect(!expanded && IsVisible && sideHint.IsVisible && !hit.IsVisible &&
                sideHint.ActualWidth == HintWidth && sideHint.ActualHeight == HintHeight, "right hint only");
            Expect((GetStyle(hwnd, ExtendedStyle) & TransparentStyle) != 0, "hint passes clicks through");
            cursor = new Point(Width - 1, 1);
            Pump(80);
            Expect(!hover.IsEnabled && sideHint.IsVisible, "outside hint does not trigger");
            cursor = new Point(Width - 1, (Height - HintHeight) * .75 + 1);
            Pump(220);
            Expect(hover.IsEnabled && mini.IsVisible && !sideHint.IsVisible, "right edge preview");
            cursor = new Point(-1, -1);
            Pump(80);
            Expect(!expanded && !hover.IsEnabled && sideHint.IsVisible, "quick pass restores hint");
            cursor = new Point(Width - 1, (Height - HintHeight) * .75 + HintHeight - 1);
            Pump(440);
            Expect(expanded && !sideHint.IsVisible && panel.IsVisible && (GetStyle(hwnd, ExtendedStyle) & TransparentStyle) == 0,
                "right edge dwell expands");
            SetPin(true);
            // Drive the captured handle in a real offscreen window without moving the desktop pointer.
            Action press = delegate {
                cursor = new Point(22, 25);
                handle.RaiseEvent(new MouseButtonEventArgs(Mouse.PrimaryDevice, 0, MouseButton.Left) {
                    RoutedEvent = MouseLeftButtonDownEvent });
                Expect(dragging, "handle captured");
            };
            Action<Point> drag = delegate(Point screen) {
                cursor = new Point(screen.X - Left, screen.Y - Top);
                MoveHandle(false);
                cursor = new Point(screen.X - Left, screen.Y - Top);
            };
            Action release = delegate {
                handle.RaiseEvent(new MouseButtonEventArgs(Mouse.PrimaryDevice, 0, MouseButton.Left) {
                    RoutedEvent = MouseLeftButtonUpEvent });
                Expect(!dragging && !handle.IsMouseCaptured, "handle released");
            };
            press();
            release();
            Expect(preferences.Edge == "right", "click without drag keeps current edge");
            press();
            drag(new Point(area.Left + 35, area.Top + 225));
            Expect(Top == area.Top + 200 && Left == area.Left + 13, "panel follows both axes");
            handle.ReleaseMouseCapture();
            Expect(Left + Width == area.Right && Top == area.Top + 300, "capture loss cancels drag");
            press();
            drag(new Point(area.Left + 35, area.Top + 225));
            release();
            var saved = new Storage(folder).LoadSettings(.1);
            Expect(Left == area.Left && Top == area.Top + 200 && saved.Edge == "left" && saved.Position == 50,
                "left snap and persist on release");
            cursor = new Point(-10, -10);
            SetPin(false);
            Pump(310);
            Expect(!expanded && sideHint.IsVisible && sideHint.TranslatePoint(new Point(), root).X == 0, "left hint");
            cursor = new Point(0, Height / 2);
            Pump(440);
            Expect(expanded, "left edge dwell");
            SetPin(true);
            press();
            drag(new Point(area.Left + 422, area.Bottom + 20));
            release();
            Expect(preferences.Edge == "bottom" && Top + Height == area.Bottom && Left == area.Left + 400,
                "bottom snap avoids taskbar");
            cursor = new Point(-10, -10);
            SetPin(false);
            Pump(310);
            Expect(!IsVisible && !sideHint.IsVisible, "bottom hides completely");
            cursor = new Point(Width / 2, Height - 1);
            Pump(440);
            Expect(expanded, "bottom dwell expands");
            SetPin(true);
            press();
            drag(new Point(area.Left + 222, area.Top + 5));
            release();
            Expect(preferences.Edge == "top" && Top == area.Top && Left == area.Left + 200, "top snap");
            press();
            drag(new Point(area.Right - 2, area.Top + 125));
            release();
            Expect(preferences.Edge == "right" && Left + Width == area.Right && Top == area.Top + 100, "right snap");
            var other = new Rect(area.Left - 900, area.Top - 200, 900, 600);
            var secondary = new DisplayTarget("external",
                new Rect(other.Left, other.Top, 900, 640), other, false);
            displays = new[] { primary, secondary };
            press();
            drag(new Point(other.Left + 172, other.Bottom + 15));
            release();
            Expect(Top + Height == other.Bottom && Left == other.Left + 150, "external taskbar");
            press();
            drag(new Point(other.Right - 1, other.Top + 75));
            release();
            saved = store.LoadSettings(0);
            Expect(saved.Monitor == "external" && saved.Edge == "right" && saved.Position == 25 &&
                Left + Width == other.Right, "cross-screen snap and position");
            using (var stream = Tests.Layout())
            {
                var restart = new Island(new Storage(folder), stream, delegate { });
                try
                {
                    restart.displays = new[] { primary };
                    restart.PositionWindow();
                    Expect(restart.Left + restart.Width == area.Right && restart.Top == area.Top + 100,
                        "unplugged external falls back to primary");
                    restart.displays = new[] { secondary, primary };
                    restart.fullscreen = delegate { return false; };
                    restart.cursorPosition = delegate { return new Point(-10, -10); };
                    restart.PositionWindow();
                    restart.Topmost = false;
                    restart.Show();
                    Pump(90);
                    Expect(!restart.expanded && !restart.hit.IsVisible && restart.sideHint.IsVisible &&
                        restart.Left == Left && restart.Top == Top, "restart into side hint at saved position");
                    restart.CenterIsland();
                    Pump(80);
                    Expect(!restart.IsVisible && !restart.sideHint.IsVisible, "reset from tray while hidden");
                }
                finally { restart.Close(); }
            }
            CenterIsland();
            Expect(preferences.Edge == "top" && preferences.Position == 50 && Top == other.Top, "center returns to top");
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
                w.fullscreen = delegate { return false; };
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
                Pump(245);
                cursor = new Point(w.Width / 2, 24);
                Pump(90);
                Expect(w.mini.IsVisible && !w.expanded, "shorter than dwell");
                Pump(545);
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
                var link = w.reader.Document.Blocks.OfType<Paragraph>().SelectMany(p => p.Inlines.OfType<Hyperlink>()).First();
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
                Pump(650);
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
