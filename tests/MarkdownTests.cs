using System;
using System.IO;
using System.Linq;
using System.Windows;
using System.Windows.Documents;

namespace IslandNote
{
    internal sealed partial class Island
    {
        internal static void CheckMarkdown(Stream layout)
        {
            string folder = Path.GetFullPath(Path.Combine("work", "md-" + Guid.NewGuid().ToString("N")));
            string copy = null;
            Uri opened = null;
            var w = new Island(new Storage(folder), layout, uri => opened = uri);
            try
            {
                w.Left = w.Top = -30000;
                w.fullscreen = delegate { return false; };
                w.cursorPosition = delegate { return new Point(10, 10); };
                w.copyText = text => copy = text;
                w.Topmost = false;
                w.Show();
                w.Reveal();
                w.Edit(false);
                var source = String.Join("\r\n", new[] {
                    "# 读书清单", "## 小标题", "**重点** *斜体* ~~删除~~ `www.code.org`",
                    "- [x] 已读", "- [ ] 未读", "* 另一项", "3. 编号", "> 摘录", "---",
                    "[文档](https://example.org/path_(v2))  www.example.org。",
                    "```cs", "**原样** https://code.example.org", "```",
                    "| 状态 | 进度 |", "| --- | ---: |", "| **已读** | 80% |",
                    "![截图](https://img.example.org/1.png) <img src=\"https://unsafe.example.org\">",
                    "[本机](file:///C:/demo) [脚本](javascript:alert(1)) [伪装](https://name@host.org)",
                    "_斜体_ __粗体__ snake_case_value"
                });
                w.editor.Text = source;
                w.Finish();
                Pump(300);
                var doc = w.reader.Document;
                var paragraphs = doc.Blocks.OfType<Paragraph>().ToList();
                Expect(w.Current.Body == source && new Storage(folder).Load().Notes[0].Body == source, "save original Markdown");
                w.CopyNote();
                Expect(copy == source, "full copy remains Markdown");
                var visible = new TextRange(doc.ContentStart, doc.ContentEnd).Text;
                Expect(visible.Contains("读书清单") && !visible.Contains("# 读书") &&
                    paragraphs[0].FontSize > paragraphs[1].FontSize && paragraphs[1].FontSize > doc.FontSize, "heading sizes");
                var spans = paragraphs[2].Inlines.OfType<Span>().ToList();
                Expect(spans.Count == 3 && spans[0].FontWeight == FontWeights.Bold && spans[1].FontStyle == FontStyles.Italic &&
                    spans[2].TextDecorations == TextDecorations.Strikethrough, "emphasis, italic and strike");
                Expect(visible.Contains("☑") && visible.Contains("☐") && visible.Contains("•") && visible.Contains("3.") &&
                    paragraphs[7].BorderThickness.Left > 0 && paragraphs[8].BorderThickness.Bottom > 0, "tasks, lists, quote and separator");
                Expect(visible.Contains("www.code.org") && visible.Contains("**原样** https://code.example.org") &&
                    visible.Contains("snake_case_value"), "no formatting in code or identifiers");
                var table = doc.Blocks.OfType<Table>().Single();
                Expect(table.Columns.Count == 2 && table.RowGroups[0].Rows.Count == 2 &&
                    table.RowGroups[0].Rows[1].Cells[1].Blocks.FirstBlock.TextAlignment == TextAlignment.Right, "simple aligned table");
                var anchors = paragraphs.SelectMany(p => p.Inlines.OfType<Hyperlink>()).ToList();
                Expect(w.links == 2 && anchors.Count == 2 && opened == null && visible.Contains("<img src=") &&
                    visible.Contains("![截图]") && visible.Contains("javascript:alert(1)"), "only valid web links are active");
                anchors[0].RaiseEvent(new RoutedEventArgs(Hyperlink.ClickEvent));
                Expect(opened.AbsoluteUri == "https://example.org/path_(v2)" && visible.Contains("文档") &&
                    !visible.Contains("path_(v2)"), "Markdown label and balanced URL");
                anchors[1].RaiseEvent(new RoutedEventArgs(Hyperlink.ClickEvent));
                Expect(opened.AbsoluteUri == "https://www.example.org/", "bare link still works");
                double oldSize = paragraphs[0].FontSize;
                w.preferences.FontSize += 3;
                w.ApplyAppearance();
                Expect(paragraphs[0].FontSize > oldSize && paragraphs[0].LineHeight > doc.LineHeight, "heading style follows live settings");
                w.ShowList();
                w.query.Text = "path_(v2)";
                Expect(w.matches.Items.Count == 1, "search includes original link destination");
                w.CloseList();
                w.Edit(false);
                Expect(w.editor.Text == source, "return to unmodified source");
                var fence = w.Document("~~~text\n*literal* https://example.org");
                Expect(w.links == 0 && new TextRange(fence.ContentStart, fence.ContentEnd).Text.Contains("*literal*"), "unclosed tilde fence");
                var emptyCells = (Table)w.Document("|a|b|\n|---|---|\n||test|\n|test||").Blocks.FirstBlock;
                Expect(emptyCells.RowGroups[0].Rows.Count == 3, "table retains empty outer cells");
                string malformed = String.Concat(Enumerable.Repeat("[](", 5000));
                var broken = w.Document(malformed);
                Expect(new TextRange(broken.ContentStart, broken.ContentEnd).Text.TrimEnd() == malformed, "unbalanced links stay literal");
                string large = new string('*', 530000) + "end";
                var raw = w.Document(large);
                Expect(raw.Blocks.Count == 1 && ((Run)((Paragraph)raw.Blocks.FirstBlock).Inlines.FirstInline).Text == large,
                    "oversize source preserved without formatting");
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
