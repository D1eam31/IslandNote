using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Threading;

namespace IslandNote
{
    internal sealed partial class Island
    {
        sealed class SearchRow
        {
            internal int Index;
            public string Number { get; set; }
            public string Title { get; set; }
            public string Preview { get; set; }
        }

        bool searching;
        Grid library;
        ListBox matches;
        TextBox query;
        IInputElement previousFocus;

        void SetupSearch()
        {
            library = Get<Grid>("Library");
            matches = Get<ListBox>("Matches");
            query = Get<TextBox>("Query");
            query.TextChanged += delegate { FilterNotes(); };
            Btn("Dismiss").Click += delegate { CloseList(); };
            matches.PreviewMouseLeftButtonUp += delegate(object sender, MouseButtonEventArgs e) {
                var item = ItemsControl.ContainerFromElement(matches, e.OriginalSource as DependencyObject) as ListBoxItem;
                if (item == null) return;
                e.Handled = true;
                OpenResult(item.Content as SearchRow);
            };
        }

        void ShowList()
        {
            if (modal || dragging) return;
            Expand();
            leave.Stop();
            if (!searching) previousFocus = Keyboard.FocusedElement;
            searching = true;
            panel.Visibility = Visibility.Collapsed;
            library.Visibility = Visibility.Visible;
            if (query.Text.Length > 0) query.Clear(); else FilterNotes();
            Activate();
            // Let the context menu release focus first.
            Dispatcher.BeginInvoke(DispatcherPriority.Input, new Action(delegate { if (searching) query.Focus(); }));
        }

        void CloseList()
        {
            searching = false;
            library.Visibility = Visibility.Collapsed;
            matches.ItemsSource = null;
            panel.Visibility = Visibility.Visible;
            if (editing) (previousFocus == titleEdit ? titleEdit : editor).Focus();
            else reader.Focus();
            previousFocus = null;
            RestoreOffset();
            ScheduleClose();
        }

        static string Snippet(string body, int match)
        {
            if (String.IsNullOrWhiteSpace(body)) return "暂无正文";
            int start = Math.Max(0, match - 9);
            if (start > 0 && Char.IsLowSurrogate(body[start])) start--;
            int end = Math.Min(body.Length, start + 120);
            if (end < body.Length && Char.IsLowSurrogate(body[end])) end--;
            return (start > 0 ? "…" : "") + body.Substring(start, end - start)
                .Replace('\r', ' ').Replace('\n', ' ').Replace('\t', ' ').Trim() + (end < body.Length ? "…" : "");
        }

        void FilterNotes()
        {
            string term = query.Text.Trim();
            LabelFor("SearchPrompt").Visibility = ShowIf(query.Text.Length == 0);
            var results = new List<SearchRow>();
            for (int index = 0; index < book.Notes.Count; index++)
            {
                Note note = book.Notes[index];
                string title = Caption(note);
                int at = note.Body.IndexOf(term, StringComparison.OrdinalIgnoreCase);
                if (at < 0 && title.IndexOf(term, StringComparison.OrdinalIgnoreCase) < 0) continue;
                results.Add(new SearchRow { Index = index, Title = title, Preview = Snippet(note.Body, at),
                    Number = (index == book.Selected ? "当前  ·  " : "") + (index + 1) });
            }
            matches.ItemsSource = results;
            LabelFor("NoMatches").Visibility = ShowIf(results.Count == 0);
            LabelFor("MatchCount").Text = term.Length == 0 ? results.Count + " 条" : results.Count + " / " + book.Notes.Count;
            if (results.Count > 0) FocusResult(term.Length == 0 ? book.Selected : 0);
        }

        void FocusResult(int index)
        {
            if (matches.Items.Count == 0) return;
            matches.SelectedIndex = Math.Max(0, Math.Min(matches.Items.Count - 1, index));
            matches.ScrollIntoView(matches.SelectedItem);
        }

        void OpenResult(SearchRow row)
        {
            if (row == null) return;
            CloseList();
            if (row.Index != book.Selected) SelectNote(row.Index);
            if (!editing) reader.Focus();
        }

        void SearchKeys(KeyEventArgs e)
        {
            switch (e.Key)
            {
                case Key.Escape: CloseList(); break;
                case Key.Enter: OpenResult(matches.SelectedItem as SearchRow); break;
                case Key.Up: FocusResult(matches.SelectedIndex - 1); break;
                case Key.Down: FocusResult(matches.SelectedIndex + 1); break;
                case Key.F:
                    if (Keyboard.Modifiers != ModifierKeys.Control) return;
                    query.Focus();
                    query.SelectAll();
                    break;
                default: return;
            }
            e.Handled = true;
        }
    }
}
