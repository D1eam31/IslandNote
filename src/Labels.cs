using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Controls;

namespace IslandNote
{
    internal sealed partial class Island
    {
        ComboBox categoryFilter, tagFilter;
        TextBox categoryEdit, tagsEdit;
        Note labelNote;
        bool updatingFilters;

        // Null matches all values. Empty means only notes without this field.
        sealed class FilterOption
        {
            internal string Value;
            internal string Caption;
            public override string ToString() { return Caption; }
        }

        static string FilterValue(ComboBox box)
        {
            var selected = box.SelectedItem as FilterOption;
            return selected == null ? null : selected.Value;
        }

        bool HasFilter
        {
            get { return !String.IsNullOrWhiteSpace(query.Text) || categoryFilter.SelectedIndex > 0 || tagFilter.SelectedIndex > 0; }
        }

        void SetupLabels()
        {
            categoryFilter = Get<ComboBox>("CategoryFilter");
            tagFilter = Get<ComboBox>("TagFilter");
            categoryEdit = Get<TextBox>("CategoryEdit");
            tagsEdit = Get<TextBox>("TagsEdit");
            categoryFilter.SelectionChanged += delegate { if (!updatingFilters) FilterNotes(); };
            tagFilter.SelectionChanged += delegate { if (!updatingFilters) FilterNotes(); };
            Btn("ResetFilters").Click += delegate { RefreshFilters(true); query.Focus(); };
            Btn("ClearLabels").Click += delegate { categoryEdit.Clear(); tagsEdit.Clear(); categoryEdit.Focus(); };
            Btn("CancelLabels").Click += delegate { FinishLabels(false); };
            Btn("SaveLabels").Click += delegate { FinishLabels(true); };
        }

        static void Options(ComboBox box, SortedSet<string> names, string title, string missing, bool reset)
        {
            string old = reset ? null : FilterValue(box);
            var choices = new List<FilterOption> {
                new FilterOption { Caption = "全部" + title },
                new FilterOption { Caption = missing, Value = "" }
            };
            foreach (string name in names)
                choices.Add(new FilterOption { Caption = title + " · " + name, Value = name });
            box.ItemsSource = choices;
            box.SelectedIndex = Math.Max(0, choices.FindIndex(o => String.Equals(o.Value, old, StringComparison.OrdinalIgnoreCase)));
        }

        void RefreshFilters(bool reset, Note focus = null)
        {
            var categories = new SortedSet<string>(StringComparer.OrdinalIgnoreCase);
            var tags = new SortedSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (Note note in book.Notes)
            {
                if (note.Category != "") categories.Add(note.Category);
                tags.UnionWith(note.Tags);
            }
            updatingFilters = true;
            if (reset) query.Clear();
            Options(categoryFilter, categories, "分类", "未分类", reset);
            Options(tagFilter, tags, "标签", "无标签", reset);
            updatingFilters = false;
            FilterNotes(focus);
        }

        void EditLabels(Note note)
        {
            labelNote = note;
            LabelFor("LabelTitle").Text = Caption(note);
            categoryEdit.Text = note.Category;
            tagsEdit.Text = String.Join("，", note.Tags);
            library.Visibility = Visibility.Collapsed;
            Get<Grid>("LabelEditor").Visibility = Visibility.Visible;
            categoryEdit.Focus();
            categoryEdit.SelectAll();
        }

        void FinishLabels(bool save)
        {
            Note note = labelNote;
            labelNote = null;
            Get<Grid>("LabelEditor").Visibility = Visibility.Collapsed;
            library.Visibility = Visibility.Visible;
            if (save)
            {
                note.Category = categoryEdit.Text.Trim();
                note.Tags = Note.ParseTags(tagsEdit.Text);
                Changed();
                Flush();
                RefreshFilters(false, note);
            }
            query.Focus();
        }
    }
}
