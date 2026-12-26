using System;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Documents;
using System.Windows.Input;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Threading;

namespace IslandNote
{
    internal sealed partial class Island : Window
    {
        readonly Grid root, mini, panel, hit;
        readonly RichTextBox reader;
        readonly TextBox editor, titleEdit;
        readonly TextBlock status;
        readonly Storage store;
        readonly Notebook book;
        readonly Action<Uri> openLink;
        readonly DispatcherTimer saveTimer = Timer(380), toastTimer = Timer(2000);
        bool editing, syncing, dirty, saveError, modal;
        int links, renderId;
        Note Current { get { return book.Notes[book.Selected]; } }

        static DispatcherTimer Timer(int ms)
        {
            return new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(ms) };
        }

        T Get<T>(string name) where T : class { return (T)root.FindName(name); }
        Button Btn(string name) { return Get<Button>(name); }
        TextBlock LabelFor(string name) { return Get<TextBlock>(name); }
        static Visibility ShowIf(bool value) { return value ? Visibility.Visible : Visibility.Collapsed; }

        public Island(Storage storage, Stream layout, Action<Uri> launch)
        {
            store = storage;
            book = store.Load();
            openLink = launch;
            Title = "便签岛 · IslandNote";
            WindowStyle = WindowStyle.None;
            ResizeMode = ResizeMode.NoResize;
            AllowsTransparency = true;
            Topmost = true;
            Background = Brushes.Transparent;
            ShowActivated = ShowInTaskbar = false;
            root = (Grid)XamlReader.Load(layout);
            Content = root;
            mini = Get<Grid>("Mini");
            panel = Get<Grid>("Panel");
            hit = Get<Grid>("Hit");
            reader = Get<RichTextBox>("Reader");
            editor = Get<TextBox>("Editor");
            titleEdit = Get<TextBox>("TitleEdit");
            status = LabelFor("Status");
            editor.TextChanged += OnText;
            titleEdit.TextChanged += OnText;
            titleEdit.KeyDown += delegate(object s, KeyEventArgs e) {
                if (e.Key == Key.Enter) { editor.Focus(); e.Handled = true; }
            };
            reader.AddHandler(ScrollViewer.ScrollChangedEvent, new ScrollChangedEventHandler(Scrolled));
            Btn("Paste").Click += delegate { PasteNote(); };
            Btn("Copy").Click += delegate { CopyNote(); };
            Btn("New").Click += delegate { NewNote(); };
            Btn("Edit").Click += delegate { if (editing) Finish(); else Edit(false); };
            Btn("Next").Click += delegate { Step(1); };
            Btn("Prev").Click += delegate { Step(-1); };
            Btn("Index").Click += delegate { ShowList(); };
            Btn("More").Click += delegate { ShowTools(); };
            LabelFor("TitleView").MouseLeftButtonUp += delegate { Edit(true); };
            PreviewKeyDown += Shortcuts;
            saveTimer.Tick += delegate { Flush(); };
            toastTimer.Tick += delegate { toastTimer.Stop(); UpdateStatus(); };
            Closing += delegate(object sender, System.ComponentModel.CancelEventArgs e) {
                if (Flush()) return;
                modal = true;
                e.Cancel = MessageBox.Show(this, "本次更改尚未保存。仍要退出吗？", "便签岛",
                    MessageBoxButton.YesNo, MessageBoxImage.Warning, MessageBoxResult.No) != MessageBoxResult.Yes;
                modal = false;
            };
            Closed += delegate {
                saveTimer.Stop(); toastTimer.Stop(); StopMotion(); DisposeTray();
            };
            SetupMotion();
            Display();
        }

        static string Caption(Note note)
        {
            return String.IsNullOrWhiteSpace(note.Title) ? "随手记" : note.Title.Trim();
        }

        void Headings()
        {
            LabelFor("TitleView").Text = Caption(Current);
            LabelFor("MiniTitle").Text = Caption(Current);
            Btn("Index").Content = (book.Selected + 1) + " / " + book.Notes.Count;
            Btn("Prev").IsEnabled = Btn("Next").IsEnabled = book.Notes.Count > 1;
        }

        void Display()
        {
            editing = false;
            Headings();
            toastTimer.Stop();
            reader.Document = Document(Current.Body);
            reader.Visibility = ShowIf(Current.Body.Length > 0);
            Get<StackPanel>("Empty").Visibility = ShowIf(Current.Body.Length == 0);
            editor.Visibility = titleEdit.Visibility = Visibility.Collapsed;
            LabelFor("TitleView").Visibility = Visibility.Visible;
            LabelFor("EditLabel").Text = "编辑";
            LabelFor("EditIcon").Text = "\uE70F";
            Btn("Edit").ToolTip = "编辑便签  Ctrl+E";
            Btn("Copy").IsEnabled = Current.Body.Length > 0;
            RestoreOffset();
            UpdateStatus();
        }

        void ApplyAppearance()
        {
            // Tint the shell only. Text, links and controls remain fully opaque.
            var shell = Get<Border>("Shell");
            var brush = shell.Background.Clone();
            brush.Opacity = 1 - preferences.Transparency / 100.0;
            shell.Background = brush;
            editor.FontSize = reader.FontSize = preferences.FontSize;
            TextBlock.SetLineHeight(editor, preferences.LineHeight);
            reader.Document.FontSize = preferences.FontSize;
            reader.Document.LineHeight = preferences.LineHeight;
        }

        // Plain text only. Link ranges refer to the exact pasted string, including CRLFs.
        FlowDocument Document(string text)
        {
            var doc = new FlowDocument { PagePadding = new Thickness(0), FontSize = preferences.FontSize,
                LineHeight = preferences.LineHeight, LineStackingStrategy = LineStackingStrategy.BlockLineHeight,
                FontFamily = new FontFamily("Segoe UI, Microsoft YaHei UI"), Foreground = new SolidColorBrush(Color.FromRgb(228,231,237)) };
            var p = new Paragraph { Margin = new Thickness(0) };
            int offset = 0;
            links = 0;
            foreach (WebLink match in Links.Find(text))
            {
                if (match.Start > offset) p.Inlines.Add(new Run(text.Substring(offset, match.Start - offset)));
                Uri url = match.Target;
                var link = new Hyperlink(new Run(text.Substring(match.Start, match.Length))) {
                    Foreground = (Brush)root.Resources["Mint"], Cursor = Cursors.Hand, ToolTip = url.AbsoluteUri
                };
                link.Click += delegate(object s, RoutedEventArgs e) {
                    e.Handled = true;
                    try { openLink(url); }
                    catch (Exception) { Toast("无法打开，请检查默认浏览器"); }
                };
                p.Inlines.Add(link);
                offset = match.Start + match.Length;
                links++;
            }
            if (offset < text.Length) p.Inlines.Add(new Run(text.Substring(offset)));
            doc.Blocks.Add(p);
            return doc;
        }

        bool restoring;
        void RestoreOffset()
        {
            int id = ++renderId;
            restoring = true;
            Dispatcher.BeginInvoke(DispatcherPriority.Loaded, new Action(delegate {
                if (id != renderId) return;
                if (reader.IsVisible) reader.ScrollToVerticalOffset(Current.Offset);
                Dispatcher.BeginInvoke(DispatcherPriority.ContextIdle, new Action(delegate {
                    if (id == renderId) restoring = false;
                }));
            }));
        }

        void Scrolled(object sender, ScrollChangedEventArgs e)
        {
            if (!expanded || modal || restoring || editing || !reader.IsVisible || e.VerticalChange == 0) return;
            Current.Offset = Math.Max(0, e.VerticalOffset);
            Changed();
        }

        void Edit(bool title)
        {
            if (!expanded) Expand();
            editing = true;
            syncing = true;
            editor.Text = Current.Body;
            // Reset undo across notes, even when two texts happen to be identical.
            editor.IsUndoEnabled = titleEdit.IsUndoEnabled = false;
            titleEdit.Text = Current.Title;
            editor.IsUndoEnabled = titleEdit.IsUndoEnabled = true;
            syncing = false;
            reader.Visibility = LabelFor("TitleView").Visibility = Get<StackPanel>("Empty").Visibility = Visibility.Collapsed;
            titleEdit.Visibility = editor.Visibility = Visibility.Visible;
            LabelFor("EditLabel").Text = "完成";
            LabelFor("EditIcon").Text = "\uE73E";
            Btn("Edit").ToolTip = "完成编辑  Ctrl+Enter";
            toastTimer.Stop();
            UpdateStatus();
            Activate();
            if (title) { titleEdit.Focus(); titleEdit.SelectAll(); }
            else { editor.Focus(); editor.CaretIndex = editor.Text.Length; editor.ScrollToEnd(); }
        }

        void OnText(object sender, TextChangedEventArgs e)
        {
            if (!editing || syncing) return;
            if (sender == editor) { Current.Body = editor.Text; Current.Offset = 0; }
            else Current.Title = titleEdit.Text;
            Btn("Copy").IsEnabled = Current.Body.Length > 0;
            Headings();
            Changed();
            UpdateStatus();
        }

        void Finish()
        {
            if (!editing) return;
            Display();
            Flush();
        }

        void NewNote()
        {
            book.Notes.Add(new Note { Title = "便签 " + (book.Notes.Count + 1) });
            SelectNote(book.Notes.Count - 1);
            Edit(false);
        }

        void Step(int direction)
        {
            int n = book.Notes.Count;
            if (n > 1) SelectNote((book.Selected + direction + n) % n);
        }

        void SelectNote(int selected)
        {
            book.Selected = selected;
            Display();
            Changed();
            Flush();
        }

        void DeleteNote()
        {
            modal = true;
            var choice = MessageBox.Show(this, "删除当前便签“" + Caption(Current) + "”及其正文吗？",
                "便签岛", MessageBoxButton.YesNo, MessageBoxImage.Question, MessageBoxResult.No);
            modal = false;
            if (choice != MessageBoxResult.Yes) return;
            book.Notes.RemoveAt(book.Selected);
            if (book.Notes.Count == 0) book.Notes.Add(new Note());
            SelectNote(Math.Min(book.Selected, book.Notes.Count - 1));
        }

        void PasteNote()
        {
            string text;
            try { text = Clipboard.GetText(TextDataFormat.UnicodeText); }
            catch (Exception) { Toast("暂时无法读取剪贴板"); return; }
            if (String.IsNullOrWhiteSpace(text)) { Toast("请先复制文字"); return; }
            if (Current.Body.Length > 0) {
                book.Notes.Add(new Note { Title = "便签 " + (book.Notes.Count + 1) });
                book.Selected = book.Notes.Count - 1;
            }
            Current.Body = text;
            Current.Offset = 0;
            SelectNote(book.Selected);
        }

        void CopyNote()
        {
            if (Current.Body.Length == 0) return;
            try { Clipboard.SetText(Current.Body); Toast("已复制全文"); }
            catch (Exception) { Toast("暂时无法复制"); }
        }

        void Changed()
        {
            dirty = true;
            saveTimer.Stop(); saveTimer.Start();
        }

        public bool Flush()
        {
            saveTimer.Stop();
            if (!dirty) return true;
            try
            {
                store.Save(book);
                dirty = saveError = false;
                status.ToolTip = null;
            }
            catch (Exception ex) { saveError = true; status.ToolTip = ex.Message; }
            UpdateStatus();
            return !saveError;
        }

        void Toast(string message)
        {
            if (saveError) { UpdateStatus(); return; }
            toastTimer.Stop(); toastTimer.Start(); status.Text = message;
        }

        void UpdateStatus()
        {
            if (saveError) { status.Text = "未保存，请检查磁盘"; return; }
            if (toastTimer.IsEnabled) return;
            if (editing) status.Text = dirty ? "正在保存…" : "已保存在本机";
            else if (pinned) status.Text = "已固定展开";
            else if (Current.Body.Length == 0) status.Text = "仅保存在本机";
            else status.Text = Current.Body.Length + " 字符" + (links == 0 ? "" : "  ·  " + links + " 个链接");
        }

        void Shortcuts(object sender, KeyEventArgs e)
        {
            if (e.Key == Key.Escape) {
                if (dragging) Get<FrameworkElement>("Handle").ReleaseMouseCapture();
                else if (editing) Finish();
                else { SetPin(false); Collapse(); }
                e.Handled = true;
                return;
            }
            if ((Keyboard.Modifiers & ModifierKeys.Control) == 0) return;
            switch (e.Key)
            {
                case Key.Enter: Finish(); break;
                case Key.E: if (!editing) Edit(false); break;
                case Key.N: NewNote(); break;
                case Key.S: Flush(); break;
                case Key.Tab: Step((Keyboard.Modifiers & ModifierKeys.Shift) == 0 ? 1 : -1); break;
                case Key.V: if (editing) return; PasteNote(); break;
                default: return;
            }
            e.Handled = true;
        }
    }
}
