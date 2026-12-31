using System;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;

namespace IslandNote
{
    internal sealed partial class Island
    {
        static void CheckFullscreenGeometry()
        {
            foreach (var screen in new[] { new Rect(0, 0, 1920, 1080), new Rect(-2560, -430, 2560, 1440),
                new Rect(1536, 50, 1536, 864), new Rect(-1280.5, 0, 1280.5, 720) })
            {
                Expect(CoversMonitor("Game", false, 0, screen, screen), "borderless fullscreen");
                var client = screen;
                client.Height -= 40;
                Expect(!CoversMonitor("Browser", true, 0, client, screen), "maximized work area");
                Expect(!CoversMonitor("Editor", true, 0x00c00000, screen, screen), "ordinary maximized with hidden taskbar");
                foreach (string name in new[] { "WorkerW", "Progman", "Shell_TrayWnd", "Shell_SecondaryTrayWnd" })
                    Expect(!CoversMonitor(name, false, 0, screen, screen), "desktop and taskbars");
                client = screen;
                client.Offset(screen.Width, 0);
                Expect(!CoversMonitor("Player", false, 0, client, screen), "fullscreen on another monitor");
            }
        }

        void CheckCaptureAndSearch(string folder)
        {
            Expect(!registered && HotkeyStatus.Contains("不可用"), "registration conflict visible");
            int reads = 0;
            CaptureText(delegate { reads++; return "  "; });
            CaptureText(delegate { reads++; throw new InvalidOperationException(); });
            Expect(reads == 2 && book.Notes.Count == 1, "empty and busy clipboard do not append");
            int unregisters = 0;
            registerKey = delegate(IntPtr hwnd, int id, int mask, int key) {
                return hwnd != IntPtr.Zero && id == ClipId && key == VkV && mask == (ModNoRepeat | ModAlt | ModControl);
            };
            unregisterKey = delegate { unregisters++; return true; };
            clipboardText = delegate { reads++; return "原始文本\r\nFoo BAR  "; };
            preferences.Hotkey = "Ctrl+Alt+V";
            ApplyHotkey();
            Expect(registered && reads == 2, "alternative shortcut registered without reading clipboard");
            bool handled = false;
            var detail = new IntPtr((VkV << 16) | ModAlt | ModControl);
            HotkeyMessage(IntPtr.Zero, WmHotkey, new IntPtr(ClipId), new IntPtr((VkV << 16) | ModAlt), ref handled);
            Expect(!handled && reads == 2, "old hotkey ignored");
            HotkeyMessage(IntPtr.Zero, WmHotkey, new IntPtr(ClipId), detail, ref handled);
            Expect(handled, "active shortcut accepted");
            var saved = new Storage(folder).Load();
            Expect(reads == 3 && saved.Selected == 1 && saved.Notes.Count == 2 && saved.Notes[0].Body == "" &&
                saved.Notes[1].Body == "原始文本\r\nFoo BAR  ", "one read, independent append and immediate save");
            Edit(false);
            titleEdit.Text = "讨论纪要";
            editor.Text = "草稿内容";
            editor.Select(1, 2);
            CaptureText(delegate { reads++; return new string('纸', 300) + "Needle 🖊"; });
            saved = new Storage(folder).Load();
            Expect(reads == 4 && saved.Notes.Count == 3 && saved.Selected == 1 && saved.Notes[1].Body == "草稿内容" &&
                editing && editor.SelectionStart == 1 && editor.SelectionLength == 2, "global capture preserves unsaved draft and caret");
            preferences.Hotkey = "off";
            ApplyHotkey();
            Expect(HotkeyStatus == "已关闭" && unregisters == 1, "disabled and unregistered");
            handled = false;
            HotkeyMessage(IntPtr.Zero, WmHotkey, new IntPtr(ClipId), detail, ref handled);
            Expect(!handled && reads == 4, "disabled shortcut ignores stale messages");

            var source = HwndSource.FromHwnd(new WindowInteropHelper(this).Handle);
            Action<Key> type = delegate(Key key) {
                var args = new KeyEventArgs(Keyboard.PrimaryDevice, source, 1, key) { RoutedEvent = PreviewKeyDownEvent };
                Shortcuts(this, args);
                Expect(args.Handled, "handled search key");
            };
            ClickButton("Index");
            Pump(120);
            Expect(searching && library.IsVisible && !panel.IsVisible && matches.SelectedIndex == 1 && !ShouldClose(),
                "list shows selected note and retains keyboard interaction");
            query.Text = "纪要";
            Expect(matches.Items.Count == 1 && ((SearchRow)matches.SelectedItem).Index == 1, "title match");
            query.Text = " missing ";
            type(Key.Enter);
            Expect(searching && matches.Items.Count == 0 && LabelFor("NoMatches").IsVisible, "empty search");
            type(Key.Escape);
            Expect(!searching && editing && editor.SelectionLength == 2, "cancel preserves draft");
            ShowList();
            type(Key.Down);
            Expect(matches.SelectedIndex == 2, "down selects next");
            type(Key.Up);
            Expect(matches.SelectedIndex == 1, "up selects previous");
            query.Text = " needle ";
            var row = (SearchRow)matches.SelectedItem;
            Expect(matches.Items.Count == 1 && row.Index == 2 && row.Preview.Contains("Needle"),
                "full body search includes late matches and context");
            type(Key.Enter);
            Expect(book.Selected == 2 && !editing && !searching && new Storage(folder).Load().Selected == 2,
                "open original index and save selection");
        }

        static FrameworkElement RowAction(DependencyObject parent, string tag)
        {
            var element = parent as FrameworkElement;
            if (element != null && Equals(element.Tag, tag)) return element;
            for (int i = 0; i < VisualTreeHelper.GetChildrenCount(parent); i++)
            {
                var child = RowAction(VisualTreeHelper.GetChild(parent, i), tag);
                if (child != null) return child;
            }
            return null;
        }

        void CheckOrdering(string folder)
        {
            Note a = book.Notes[0], b = book.Notes[1], current = Current;
            Edit(false);
            editor.Text = b.Body;
            editor.Select(0, 1);
            string currentBody = current.Body, currentTitle = current.Title, otherBody = b.Body, otherTitle = b.Title;
            b.Offset = 47;
            ShowList();
            Func<int, string, FrameworkElement> action = delegate(int index, string tag) {
                matches.ScrollIntoView(matches.Items[index]);
                Pump(60);
                return RowAction(matches.ItemContainerGenerator.ContainerFromIndex(index), tag);
            };
            Action<int> pin = i => action(i, "Pin").RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            Action<int> grip = i => action(i, "Grip").RaiseEvent(new MouseButtonEventArgs(Mouse.PrimaryDevice, 0,
                MouseButton.Left) { RoutedEvent = Mouse.PreviewMouseDownEvent });
            Action<int> drop = delegate(int i) {
                var item = (ListBoxItem)matches.ItemContainerGenerator.ContainerFromIndex(i);
                DropAt(item.TranslatePoint(new Point(20, item.ActualHeight / 2), matches));
            };
            query.Text = "纪要";
            grip(0);
            Expect(reordering == null && LabelFor("ListHint").Text.Contains("清空搜索"), "filtered list disables sorting");
            pin(0);
            Expect(searching && query.Text == "纪要" && b.Pinned && book.Notes[0] == b, "pin filtered match by original index");
            query.Clear();
            pin(2);
            Expect(Current == current && current.Pinned && book.Selected == 0 && book.Notes[1] == b, "new pin comes first");
            grip(0);
            Expect(reordering != null && library.IsMouseCaptured, "drag handle captures");
            drop(1);
            Expect(book.Notes[0] == b && book.Selected == 1 && Current == current, "move within pinned group");
            grip(1);
            drop(2);
            Expect(book.Notes[2] == a && book.Selected == 1 && !library.IsMouseCaptured, "cross-group move rejected");
            CloseList();
            ShowList();
            Expect(matches.SelectedIndex == 0 && Current == current && book.Selected == 1, "list starts at first pin without switching notes");
            pin(0);
            Expect(!b.Pinned && book.Notes[1] == b && book.Notes[2] == a && book.Selected == 0, "unpinned note heads ordinary group");
            grip(2);
            drop(1);
            Expect(book.Notes[1] == a && book.Notes[2] == b && Current == current, "ordinary drag preserves current identity");
            var saved = new Storage(folder).Load();
            Expect(saved.Selected == 0 && saved.Notes[0].Pinned && saved.Notes[1].Body == a.Body &&
                saved.Notes[2].Title == b.Title, "order and selection saved immediately");
            Expect(saved.Notes.Count == 3 && saved.Notes[0].Body == currentBody && saved.Notes[0].Title == currentTitle &&
                saved.Notes[2].Body == otherBody && saved.Notes[2].Title == otherTitle && saved.Notes[2].Offset == 47 &&
                !saved.Notes[2].Pinned, "reorder preserves duplicate text, titles, offset and unpin");
            CloseList();
            Expect(editing && editor.SelectionLength == 1 && editor.Text == current.Body, "sorting preserves live editor");
        }

        void CheckLabels(string folder)
        {
            var current = Current;
            Note other = book.Notes[2];
            preferences.Width = 360;
            preferences.Height = 250;
            PositionWindow();
            ShowList();
            Action<int, string> press = delegate(int index, string tag) {
                matches.ScrollIntoView(matches.Items[index]);
                Pump(70);
                RowAction(matches.ItemContainerGenerator.ContainerFromIndex(index), tag).RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            };
            press(2, "Labels");
            Pump(80);
            Expect(labelNote == other && !library.IsVisible && Btn("SaveLabels").IsVisible &&
                Btn("SaveLabels").TranslatePoint(new Point(0, 30), root).Y <= Height, "label editor fits smallest layout");
            categoryEdit.Text = "  项目受理  ";
            tagsEdit.Text = " Todo,待办；todo、审核;  ，  ";
            ClickButton("SaveLabels");
            var saved = new Storage(folder).Load();
            Expect(saved.Notes[2].Category == "项目受理" && String.Join("/", saved.Notes[2].Tags) == "Todo/待办/审核" &&
                Current == current && saved.Selected == 0 && editing && editor.SelectionLength == 1, "labels saved on noncurrent note, no draft changes");
            query.Text = "受理";
            Expect(matches.Items.Count == 1 && ((SearchRow)matches.SelectedItem).Labels.Contains("#审核"), "category keyword and labels");
            query.Text = "todo";
            Expect(matches.Items.Count == 1 && ((SearchRow)matches.SelectedItem).Index == 2, "tag keyword ignores case");
            categoryFilter.IsDropDownOpen = true;
            Pump(80);
            var popup = (System.Windows.Controls.Primitives.Popup)categoryFilter.Template.FindName("PART_Popup", categoryFilter);
            Expect(popup.IsOpen && popup.Child.RenderSize.Width > 80 && popup.Child.RenderSize.Height > 50, "filter popup opens");
            categoryFilter.IsDropDownOpen = false;
            categoryFilter.SelectedIndex = 2;
            tagFilter.SelectedIndex = 2;
            query.Text = "纪要";
            Expect(matches.Items.Count == 1 && ((SearchRow)matches.SelectedItem).Filtered, "combine title and both filters");
            query.Clear();
            press(0, "Pin");
            Expect(other.Pinned && book.Notes[0] == other && Current == current && book.Selected == 1 &&
                matches.Items.Count == 1 && HasFilter, "pin under filters preserves selection and filters");
            Pump(70);
            RowAction(matches.ItemContainerGenerator.ContainerFromIndex(0), "Grip").RaiseEvent(
                new MouseButtonEventArgs(Mouse.PrimaryDevice, 0, MouseButton.Left) { RoutedEvent = Mouse.PreviewMouseDownEvent });
            Expect(reordering == null, "category and tag filter prevents dragging");
            tagFilter.SelectedIndex = 1;
            Expect(matches.Items.Count == 0, "no labels within category");
            categoryFilter.SelectedIndex = 1;
            Expect(matches.Items.Count == 2, "uncategorized and no tags");
            ClickButton("ResetFilters");
            Expect(!HasFilter && matches.Items.Count == 3, "reset filters");
            press(0, "Labels");
            ClickButton("ClearLabels");
            ClickButton("CancelLabels");
            Expect(other.Category == "项目受理" && other.Tags.Length == 3, "cancel clearing labels");
            press(0, "Labels");
            categoryEdit.Text = "新的分类";
            tagsEdit.Text = "更新";
            ClickButton("SaveLabels");
            Expect(categoryFilter.Items.Count == 3 && tagFilter.Items.Count == 3 && other.Tags[0] == "更新", "refresh options after edit");
            press(0, "Labels");
            ClickButton("ClearLabels");
            ClickButton("SaveLabels");
            saved = new Storage(folder).Load();
            Expect(saved.Notes[0].Category == "" && saved.Notes[0].Tags.Length == 0 && saved.Selected == 1 &&
                saved.Notes[0].Pinned && categoryFilter.Items.Count == 2 && tagFilter.Items.Count == 2, "clear fields, preserve ordering");
            CloseList();
        }

        internal static void CheckFeatures(Stream layout)
        {
            CheckFullscreenGeometry();
            string folder = Path.GetFullPath(Path.Combine("work", "features-" + Guid.NewGuid().ToString("N")));
            var w = new Island(new Storage(folder), layout, delegate { });
            try
            {
                var area = new Rect(-30000, -30000, 1400, 800);
                w.displays = new[] { new DisplayTarget("left", area, area, true) };
                w.preferences.Edge = "left";
                w.PositionWindow();
                w.Topmost = false;
                w.registerKey = delegate { return false; };
                w.SourceInitialized += delegate { w.SetupHotkey(); };
                bool blocked = true;
                w.fullscreen = delegate { return blocked; };
                Point cursor = new Point(0, w.Height / 2);
                w.cursorPosition = delegate { return cursor; };
                w.Show();
                Pump(120);
                Expect(!w.IsVisible && !w.sideHint.IsVisible && !w.hover.IsEnabled, "fullscreen hides side hint");
                cursor = new Point(-20, -20);
                blocked = false;
                w.AvoidFullscreen(true);
                Expect(w.sideHint.IsVisible, "hint restores after exiting fullscreen");
                w.Expand();
                w.SetPin(true);
                blocked = true;
                Expect(!w.AvoidFullscreen(true) && w.expanded, "pin protects expanded note");
                w.SetPin(false);
                w.menuOpen = true;
                Expect(!w.AvoidFullscreen(true), "menu protected");
                w.menuOpen = false;
                w.modal = true;
                Expect(!w.AvoidFullscreen(true), "modal protected");
                w.modal = false;
                w.Edit(false);
                Expect(!w.AvoidFullscreen(true) && !w.ShouldClose(), "editing protected");
                w.Finish();
                Expect(w.AvoidFullscreen(true) && !w.IsVisible && !w.expanded && !w.backdrop.Visible, "immediate fullscreen hide");
                blocked = false;
                w.AvoidFullscreen(true);
                w.Expand();
                w.Collapse();
                cursor = new Point(10, 40);
                w.Expand();
                Pump(300);
                Expect(w.expanded && w.IsVisible && !w.shrinking && w.hit.Width == w.Width, "reopen interrupts shrink");
                w.CheckCaptureAndSearch(folder);
                w.CheckOrdering(folder);
                w.CheckLabels(folder);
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
