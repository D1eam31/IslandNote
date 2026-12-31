using System;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Threading;

namespace IslandNote
{
    internal sealed partial class Island
    {
        SearchRow reordering;
        readonly DispatcherTimer edgeScroll = Timer(170);

        void ListHelp()
        {
            LabelFor("ListHint").Text = saveError ? "调整尚未保存，请检查磁盘" :
                String.IsNullOrWhiteSpace(query.Text) ? "拖动左侧手柄排序    ↑ ↓ 选择    Enter 打开    Esc 返回" :
                "清空搜索后可拖动排序    Enter 打开    Esc 返回";
        }

        void SaveOrder(Note moved)
        {
            Headings();
            Changed();
            Flush();
            FilterNotes(moved);
            query.Focus();
        }

        void SetupReorder()
        {
            matches.PreviewMouseDown += delegate(object sender, MouseButtonEventArgs e) {
                if (e.ChangedButton != MouseButton.Left) return;
                var grip = e.OriginalSource as FrameworkElement;
                if (grip == null || !Equals(grip.Tag, "Grip")) return;
                e.Handled = true;
                var row = grip.DataContext as SearchRow;
                if (row == null || row.Filtered || !library.CaptureMouse()) return;
                reordering = row;
                matches.SelectedItem = row;
                library.Cursor = Cursors.SizeNS;
                LabelFor("ListHint").Text = "拖到同组便签上松开    Esc 取消";
                edgeScroll.Start();
            };
            library.PreviewMouseMove += delegate(object sender, MouseEventArgs e) {
                if (reordering == null) return;
                e.Handled = true;
                DragTarget(e.GetPosition(matches));
            };
            library.PreviewMouseLeftButtonUp += delegate(object sender, MouseButtonEventArgs e) {
                if (reordering == null) return;
                e.Handled = true;
                DropAt(e.GetPosition(matches));
            };
            library.LostMouseCapture += delegate { if (!library.IsMouseCaptured) CancelReorder(); };
            edgeScroll.Tick += delegate {
                if (reordering == null) return;
                var p = Mouse.GetPosition(matches);
                if (p.Y >= 16 && p.Y <= matches.ActualHeight - 16) return;
                SearchRow target = DragTarget(p);
                if (target == null) return;
                int next = target.Index + (p.Y < 16 ? -1 : 1);
                if (next >= 0 && next < matches.Items.Count && book.Notes[next].Pinned == reordering.Pinned)
                    matches.ScrollIntoView(matches.Items[next]);
            };
        }

        SearchRow DragTarget(Point point)
        {
            var hitTest = matches.InputHitTest(point) as DependencyObject;
            var item = hitTest == null ? null : ItemsControl.ContainerFromElement(matches, hitTest) as ListBoxItem;
            var row = item == null ? null : item.Content as SearchRow;
            if (row == null || row.Pinned != reordering.Pinned)
            {
                matches.SelectedItem = reordering;
                LabelFor("ListHint").Text = row == null ? "移回列表继续排序    Esc 取消" : "仅可在同组内排序    可用右侧按钮更改置顶状态";
                return null;
            }
            matches.SelectedItem = row;
            LabelFor("ListHint").Text = "松开移到第 " + (row.Index + 1) + " 位    Esc 取消";
            return row;
        }

        void DropAt(Point point)
        {
            var from = reordering;
            var to = DragTarget(point);
            CancelReorder();
            if (to == null || !String.IsNullOrWhiteSpace(query.Text)) return;
            if (book.MoveWithinGroup(from.Index, to.Index)) SaveOrder(book.Notes[to.Index]);
        }

        void CancelReorder()
        {
            if (reordering == null) return;
            edgeScroll.Stop();
            matches.SelectedItem = reordering;
            reordering = null;
            library.ClearValue(CursorProperty);
            library.ReleaseMouseCapture();
            ListHelp();
        }
    }
}
