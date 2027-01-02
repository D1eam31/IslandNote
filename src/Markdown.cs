using System;
using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Documents;
using System.Windows.Media;

namespace IslandNote
{
    // Build WPF text elements directly. No HTML, XAML, embedded controls or remote resources.
    internal sealed class Markdown
    {
        readonly Brush mint;
        readonly Func<string, Uri, Hyperlink> anchor;
        readonly Brush dim = new SolidColorBrush(Color.FromArgb(75, 157, 219, 216));
        readonly Brush dark = new SolidColorBrush(Color.FromArgb(100, 5, 16, 26));
        readonly Brush codeInk = new SolidColorBrush(Color.FromRgb(194, 222, 255));
        readonly FontFamily mono = new FontFamily("Consolas, Microsoft YaHei UI");
        readonly FontFamily symbols = new FontFamily("Segoe UI Symbol");
        static readonly Regex ListMarker = new Regex(@"^([-*+]|[0-9]{1,9}[.)])[ \t]+(\[([ xX])\][ \t]+)?");
        static readonly Regex Divider = new Regex(@"^([-*_])(?:[ \t]*\1){2,}$");
        static readonly Regex CellRule = new Regex(@"^:?-{3,}:?$");
        static readonly double[] Scale = { 1.6, 1.42, 1.28, 1.16, 1.08, 1.0 };
        // Limit visual objects, not the saved text. Excess source stays readable.
        int budget = 5000, lookAhead;

        internal Markdown(Brush accent, Func<string, Uri, Hyperlink> createLink)
        {
            mint = accent;
            anchor = createLink;
        }

        internal static void SizeHeadings(FlowDocument doc)
        {
            foreach (Block block in doc.Blocks)
            {
                if (!(block.Tag is int)) continue;
                int level = (int)block.Tag;
                block.FontSize = Math.Round(doc.FontSize * Scale[level - 1]);
                block.LineHeight = doc.LineHeight + Math.Ceiling((block.FontSize - doc.FontSize) * 1.25);
            }
        }

        static Paragraph Line()
        {
            return new Paragraph { Margin = new Thickness(0) };
        }

        static int Repeat(string text, char ch)
        {
            int count = 0;
            while (count < text.Length && text[count] == ch) count++;
            return count;
        }

        internal void Render(FlowDocument doc, string source)
        {
            if (source.Length > 524288)
            {
                var raw = Line();
                raw.Inlines.Add(new Run(source));
                doc.Blocks.Add(raw);
                return;
            }
            string[] lines = source.Replace("\r\n", "\n").Replace('\r', '\n').Split('\n');
            lookAhead = 32768 + source.Length * 12;
            for (int i = 0; i < lines.Length; i++)
            {
                if (--budget <= 0)
                {
                    var tail = Line();
                    tail.Inlines.Add(new Run(String.Join("\n", lines, i, lines.Length - i)));
                    doc.Blocks.Add(tail);
                    break;
                }
                string line = lines[i], left = line.TrimStart(' ', '\t');
                string trimmed = left.TrimEnd();
                int ticks = Repeat(left, '`'), tildes = Repeat(left, '~');
                if (ticks >= 3 || tildes >= 3)
                {
                    int first = ++i;
                    while (i < lines.Length)
                    {
                        string end = lines[i].Trim();
                        if (end.Length >= Math.Max(ticks, tildes) && Repeat(end, left[0]) == end.Length) break;
                        i++;
                    }
                    var code = Line();
                    code.Padding = new Thickness(10, 6, 10, 6);
                    code.Margin = new Thickness(0, 4, 0, 4);
                    code.Background = dark;
                    code.FontFamily = mono;
                    code.Foreground = codeInk;
                    code.Inlines.Add(new Run(String.Join("\n", lines, first, i - first)));
                    doc.Blocks.Add(code);
                    continue;
                }
                if (i + 1 < lines.Length && line.Contains("|") && lines[i + 1].Contains("|") &&
                    AddTable(doc, lines, ref i)) continue;

                var p = Line();
                int hashes = Repeat(left, '#');
                Match list = ListMarker.Match(left);
                if (hashes >= 1 && hashes <= 6 && left.Length > hashes && Char.IsWhiteSpace(left[hashes]))
                {
                    p.Tag = hashes;
                    p.Margin = new Thickness(0, doc.Blocks.Count == 0 ? 0 : 6, 0, 3);
                    p.FontWeight = FontWeights.Bold;
                    p.Foreground = hashes <= 2 ? Brushes.White : mint;
                    line = left.Substring(hashes).Trim();
                }
                else if (Divider.IsMatch(trimmed))
                {
                    p.LineHeight = 2;
                    p.FontSize = 1;
                    p.Margin = new Thickness(0, 9, 0, 9);
                    p.BorderBrush = dim;
                    p.BorderThickness = new Thickness(0, 0, 0, 1);
                    line = "";
                }
                else if (left.StartsWith(">", StringComparison.Ordinal))
                {
                    p.BorderBrush = mint;
                    p.BorderThickness = new Thickness(3, 0, 0, 0);
                    p.Padding = new Thickness(10, 2, 6, 2);
                    p.Background = new SolidColorBrush(Color.FromArgb(27, 136, 230, 197));
                    line = left.Substring(1).TrimStart();
                }
                else if (list.Success)
                {
                    bool task = list.Groups[2].Success;
                    string marker = task ? (list.Groups[3].Value == " " ? "☐" : "☑") :
                        list.Groups[1].Length == 1 ? "•" : list.Groups[1].Value;
                    p.Margin = new Thickness(21 + Math.Min(6, line.Length - left.Length) * 7, 0, 0, 0);
                    p.TextIndent = -21;
                    var bullet = new Run(marker + "  ") { Foreground = mint, FontWeight = FontWeights.SemiBold };
                    if (task) bullet.FontFamily = symbols;
                    p.Inlines.Add(bullet);
                    line = left.Substring(list.Length);
                }
                InlineText(p.Inlines, line, 0);
                doc.Blocks.Add(p);
            }
            SizeHeadings(doc);
        }

        static string[] Cells(string line)
        {
            if (!line.Contains("|")) return null;
            string body = line.Trim();
            bool enclosed = body.Length >= 2 && body[0] == '|' && body[body.Length - 1] == '|';
            if (body[0] == '|') body = body.Substring(1);
            if (body.EndsWith("|", StringComparison.Ordinal)) body = body.Substring(0, body.Length - 1);
            if (!enclosed && body.IndexOf('|') < 0) return null;
            string[] cells = body.Split('|');
            if (cells.Length > 12) return null;
            for (int i = 0; i < cells.Length; i++) cells[i] = cells[i].Trim();
            return cells;
        }

        bool AddTable(FlowDocument doc, string[] lines, ref int index)
        {
            string[] header = Cells(lines[index]), rules = Cells(lines[index + 1]);
            if (header == null || rules == null || header.Length != rules.Length ||
                !Array.TrueForAll(rules, r => CellRule.IsMatch(r))) return false;
            var table = new Table { CellSpacing = 1, Margin = new Thickness(0, 5, 0, 5) };
            var group = new TableRowGroup();
            table.RowGroups.Add(group);
            foreach (string col in header) table.Columns.Add(new TableColumn { Width = new GridLength(1, GridUnitType.Star) });
            int start = index;
            for (int i = index; i < lines.Length && budget > 0; i++)
            {
                if (i == start + 1) continue;
                string[] cells = i == start ? header : Cells(lines[i]);
                if (cells == null || cells.Length != header.Length) break;
                var row = new TableRow();
                group.Rows.Add(row);
                for (int j = 0; j < cells.Length; j++)
                {
                    var p = Line();
                    if (i == start) { p.Foreground = mint; p.FontWeight = FontWeights.Bold; }
                    if (rules[j].EndsWith(":", StringComparison.Ordinal))
                        p.TextAlignment = rules[j][0] == ':' ? TextAlignment.Center : TextAlignment.Right;
                    InlineText(p.Inlines, cells[j], 0);
                    row.Cells.Add(new TableCell(p) { Background = i == start ? dim : dark, Padding = new Thickness(5, 3, 5, 3) });
                    budget--;
                }
                index = Math.Max(i, start + 1);
            }
            doc.Blocks.Add(table);
            return true;
        }

        // A bounded look-ahead keeps malformed delimiters and deep nesting inexpensive.
        int Find(string text, string token, int start, int limit)
        {
            int count = Math.Min(limit, text.Length - start);
            int found = text.IndexOf(token, start, count, StringComparison.Ordinal);
            lookAhead -= found < 0 ? count : found - start;
            return found;
        }

        Inline NamedLink(string text, int at, out int end)
        {
            end = at;
            bool image = text[at] == '!';
            int first = at + (image ? 2 : 1);
            int labelEnd = Find(text, "](", first, 512);
            if (labelEnd < 0 || text.IndexOf('[', first, labelEnd - first) >= 0) return null;
            int targetStart = labelEnd + 2, depth = 1;
            for (int i = targetStart; i < text.Length && i - targetStart <= 32768; i++)
            {
                if (--lookAhead < 0) return null;
                if (text[i] == '(') depth++;
                if (text[i] != ')' || --depth > 0) continue;
                end = i + 1;
                Uri url = image ? null : Links.WebTarget(text.Substring(targetStart, i - targetStart).Trim());
                if (url == null) return new Run(text.Substring(at, end - at));
                string label = text.Substring(first, labelEnd - first);
                return anchor(String.IsNullOrWhiteSpace(label) ? url.AbsoluteUri : label, url);
            }
            return null;
        }

        static bool WordChar(char c)
        {
            return c <= 127 && Char.IsLetterOrDigit(c);
        }

        void InlineText(InlineCollection output, string text, int depth)
        {
            int start = 0;
            using (var bare = Links.Find(text).GetEnumerator())
            {
                bool more = bare.MoveNext();
                for (int i = 0; i < text.Length && budget > 0 && lookAhead > 0; i++)
                {
                    while (more && bare.Current.Start < i) more = bare.MoveNext();
                    char c = text[i];
                    int end = i;
                    Inline item = null;
                    if (more && bare.Current.Start == i)
                    {
                        WebLink url = bare.Current;
                        end = i + url.Length;
                        item = anchor(text.Substring(i, url.Length), url.Target);
                    }
                    else if (c == '\\' && i + 1 < text.Length && @"\*`_~[]!".IndexOf(text[i + 1]) >= 0)
                    {
                        end = i + 2;
                        item = new Run(text.Substring(i + 1, 1));
                    }
                    else if (c == '[' || (c == '!' && i + 1 < text.Length && text[i + 1] == '['))
                        item = NamedLink(text, i, out end);
                    else if (c == '<')
                    {
                        int close = Find(text, ">", i + 1, 4096);
                        if (close > i)
                        {
                            end = close + 1;
                            string content = text.Substring(i + 1, close - i - 1);
                            Uri target = Links.WebTarget(content);
                            item = target == null ? (Inline)new Run(text.Substring(i, end - i)) : anchor(content, target);
                        }
                    }
                    else if (c == '`')
                    {
                        int close = Find(text, "`", i + 1, text.Length);
                        if (close > i + 1)
                        {
                            item = new Run(text.Substring(i + 1, close - i - 1)) {
                                FontFamily = mono, Foreground = codeInk, Background = dark };
                            end = close + 1;
                        }
                    }
                    else if (depth < 4 && (c == '*' || c == '_' || c == '~'))
                    {
                        if (c == '_' && i > 0 && WordChar(text[i - 1])) continue;
                        int width = 1;
                        while (width < 3 && i + width < text.Length && text[i + width] == c) width++;
                        if (c == '~' && width != 2) continue;
                        if (i + width == text.Length || Char.IsWhiteSpace(text[i + width])) continue;
                        int close = Find(text, new string(c, width), i + width, 4096);
                        if (close <= i + width || Char.IsWhiteSpace(text[close - 1]) ||
                            (c == '_' && close + width < text.Length && WordChar(text[close + width]))) continue;
                        var span = new Span();
                        if (c == '~') span.TextDecorations = TextDecorations.Strikethrough;
                        else
                        {
                            if (width >= 2) span.FontWeight = FontWeights.Bold;
                            if (width != 2) span.FontStyle = FontStyles.Italic;
                        }
                        InlineText(span.Inlines, text.Substring(i + width, close - i - width), depth + 1);
                        item = span;
                        end = close + width;
                    }
                    if (item == null) continue;
                    if (i > start) output.Add(new Run(text.Substring(start, i - start)));
                    output.Add(item);
                    budget--;
                    start = end;
                    i = end - 1;
                }
            }
            if (start < text.Length) output.Add(new Run(text.Substring(start)));
        }
    }
}
