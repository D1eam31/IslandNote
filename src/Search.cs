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
            public bool Pinned { get; set; }
            public bool Filtered { get; set; }
            public string Number { get; set; }
            public string Title { get; set; }
            public string Preview { get; set; }
            public string Labels { get; set; }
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
            SetupLabels();
            query.TextChanged += delegate { if (!updatingFilters) FilterNotes(); };
            Btn("Dismiss").Click += delegate { CloseList(); };
            matches.AddHandler(Button.ClickEvent, new RoutedEventHandler(delegate(object sender, RoutedEventArgs e) {
                var button = e.OriginalSource as Button;
                var row = button == null ? null : button.DataContext as SearchRow;
                if (row == null) return;
                e.Handled = true;
                if ((string)button.Tag == "Pin")
                {
                    Note moved = book.Notes[row.Index];
                    book.TogglePin(row.Index);
                    SaveOrder(moved);
                }
                else if ((string)button.Tag == "Labels") EditLabels(book.Notes[row.Index]);
                else OpenResult(row);
            }));
            SetupReorder();
        }

        void ShowList()
        {
            if (modal || dragging || labelNote != null) return;
            Expand();
            leave.Stop();
            if (!searching) previousFocus = Keyboard.FocusedElement;
            searching = true;
            panel.Visibility = Visibility.Collapsed;
            library.Visibility = Visibility.Visible;
            RefreshFilters(true);
            Activate();
            // Let the context menu release focus first.
            Dispatcher.BeginInvoke(DispatcherPriority.Input, new Action(delegate { if (searching && labelNote == null) query.Focus(); }));
        }

        void CloseList()
        {
            if (labelNote != null) FinishLabels(false);
            CancelReorder();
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

        void FilterNotes(Note focus = null)
        {
            CancelReorder();
            string term = query.Text.Trim();
            bool filtered = HasFilter;
            string category = FilterValue(categoryFilter), tag = FilterValue(tagFilter);
            ListHelp();
            LabelFor("SearchPrompt").Visibility = ShowIf(query.Text.Length == 0);
            var results = new List<SearchRow>();
            for (int index = 0; index < book.Notes.Count; index++)
            {
                Note note = book.Notes[index];
                if (category != null && !String.Equals(note.Category, category, StringComparison.OrdinalIgnoreCase)) continue;
                if (tag != null && (tag == "" ? note.Tags.Length != 0 :
                    !Array.Exists(note.Tags, t => String.Equals(t, tag, StringComparison.OrdinalIgnoreCase)))) continue;
                string title = Caption(note);
                int at = note.Body.IndexOf(term, StringComparison.OrdinalIgnoreCase);
                if (at < 0 && title.IndexOf(term, StringComparison.OrdinalIgnoreCase) < 0 &&
                    note.Category.IndexOf(term, StringComparison.OrdinalIgnoreCase) < 0 &&
                    !Array.Exists(note.Tags, t => t.IndexOf(term, StringComparison.OrdinalIgnoreCase) >= 0)) continue;
                results.Add(new SearchRow { Index = index, Title = title, Preview = Snippet(note.Body, at),
                    Pinned = note.Pinned, Filtered = filtered,
                    Labels = (note.Category == "" ? "未分类" : note.Category) +
                        (note.Tags.Length == 0 ? "" : "   ·   #" + String.Join("  #", note.Tags)),
                    Number = (index == book.Selected ? "当前  ·  " : "") + (index + 1) });
            }
            matches.ItemsSource = results;
            LabelFor("NoMatches").Visibility = ShowIf(results.Count == 0);
            LabelFor("MatchCount").Text = !filtered ? results.Count + " 条" : results.Count + " / " + book.Notes.Count;
            if (results.Count > 0) FocusResult(focus != null ? results.FindIndex(r => book.Notes[r.Index] == focus) :
                !filtered && !book.Notes[0].Pinned ? book.Selected : 0);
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
            if (labelNote != null)
            {
                if (e.Key == Key.Escape || e.Key == Key.Enter)
                {
                    FinishLabels(e.Key == Key.Enter);
                    e.Handled = true;
                }
                return;
            }
            if (categoryFilter.IsDropDownOpen || tagFilter.IsDropDownOpen) return;
            if ((categoryFilter.IsKeyboardFocusWithin || tagFilter.IsKeyboardFocusWithin) &&
                (e.Key == Key.Up || e.Key == Key.Down)) return;
            if (reordering != null)
            {
                if (e.Key == Key.Escape) CancelReorder();
                e.Handled = true;
                return;
            }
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
