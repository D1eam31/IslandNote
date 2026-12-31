using System;
using System.Runtime.Serialization;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Media;

namespace IslandNote
{
    [DataContract]
    internal sealed class DisplaySettings
    {
        [DataMember(Name = "position", IsRequired = true)] public double Position = 50;
        [DataMember(Name = "edge")] public string Edge = "top";
        [DataMember(Name = "monitor")] public string Monitor = "";
        [DataMember(Name = "width", IsRequired = true)] public int Width = 466;
        [DataMember(Name = "height", IsRequired = true)] public int Height = 365;
        [DataMember(Name = "hover_ms", IsRequired = true)] public int HoverMs = 400;
        [DataMember(Name = "font_size")] public int FontSize = 15;
        [DataMember(Name = "line_gap")] public int LineGap = 6;
        [DataMember(Name = "transparency")] public int Transparency;
        [DataMember(Name = "blur")] public int Blur = 55;
        [DataMember(Name = "leave_ms")] public int LeaveMs = 300;
        [DataMember(Name = "hotkey")] public string Hotkey = "Alt+V";

        // DataContractJsonSerializer skips field initializers. Older files have only
        // the four layout fields, and zero is a valid gap or close delay.
        [OnDeserializing]
        void SetDefaults(StreamingContext context)
        {
            var defaults = new DisplaySettings();
            Edge = defaults.Edge;
            FontSize = defaults.FontSize;
            LineGap = defaults.LineGap;
            Blur = defaults.Blur;
            LeaveMs = defaults.LeaveMs;
            Hotkey = defaults.Hotkey;
        }

        public double LineHeight { get { return Math.Ceiling(FontSize * 1.25) + LineGap; } }
        public bool OnSide { get { return Edge == "left" || Edge == "right"; } }

        public DisplaySettings Normalized()
        {
            return new DisplaySettings {
                Edge = OnSide || Edge == "bottom" ? Edge : "top",
                Monitor = Monitor ?? "",
                Hotkey = Hotkey == "Alt+V" || Hotkey == "Ctrl+Alt+V" ? Hotkey : "off",
                Position = Double.IsNaN(Position) ? 50 : Math.Min(100, Math.Max(0, Position)),
                Width = Math.Min(1200, Math.Max(360, Width)),
                Height = Math.Min(900, Math.Max(250, Height)),
                HoverMs = Math.Min(2000, Math.Max(100, HoverMs)),
                FontSize = Math.Min(32, Math.Max(11, FontSize)),
                LineGap = Math.Min(24, Math.Max(0, LineGap)),
                Transparency = Math.Min(85, Math.Max(0, Transparency)),
                Blur = Math.Min(100, Math.Max(0, Blur)),
                LeaveMs = Math.Min(5000, Math.Max(0, LeaveMs))
            };
        }
    }

    internal sealed partial class Island
    {
        void ShowSettings()
        {
            if (modal) return;
            modal = true;
            var original = preferences;
            bool saved = false;
            try
            {
                var dialog = new DisplayDialog(this, CurrentDisplay().Area, original);
                dialog.Preview = delegate(DisplaySettings settings) {
                    preferences = settings;
                    PositionWindow();
                };
                dialog.Save = store.SaveSettings;
                saved = dialog.ShowDialog() == true;
            }
            finally
            {
                if (!saved) preferences = original;
                PositionWindow();
                RestoreOffset();
                modal = false;
                ScheduleClose();
            }
        }

        internal sealed class DisplayDialog : Window
        {
            const double LayoutHeight = 528, ReadingHeight = 430;
            readonly StackPanel layout = new StackPanel(), reading = new StackPanel();
            readonly Brush mint = new SolidColorBrush(Color.FromRgb(136, 230, 197));
            readonly Brush muted = new SolidColorBrush(Color.FromRgb(172, 181, 192));
            readonly Brush accent = new SolidColorBrush(Color.FromRgb(32, 59, 52));
            readonly Style buttonStyle;
            internal readonly Slider position, width, height, hoverMs, leaveMs, fontSize, lineGap, transparency, blur;
            internal readonly Button layoutTab, readingTab, reset, cancel, save;
            internal readonly UniformGrid edges = new UniformGrid { Columns = 4 };
            string edge;
            readonly string monitor, hotkey;
            internal Action<DisplaySettings> Preview;
            internal Action<DisplaySettings> Save;

            internal DisplayDialog(Island owner, Rect area, DisplaySettings initial)
            {
                Owner = owner;
                monitor = initial.Monitor;
                hotkey = initial.Hotkey;
                Title = "显示设置";
                ShowInTaskbar = false;
                Topmost = owner.Topmost;
                ResizeMode = ResizeMode.NoResize;
                WindowStyle = WindowStyle.None;
                AllowsTransparency = true;
                Background = Brushes.Transparent;
                Foreground = Brushes.WhiteSmoke;
                FontFamily = new FontFamily("Microsoft YaHei UI");
                FontSize = 13;
                Width = Math.Min(352, area.Width);
                MaxHeight = area.Height;
                Height = Math.Min(LayoutHeight, area.Height);
                // Keep the preview visible when possible. The title is a drag handle.
                double side = owner.Left + owner.Width / 2 < area.Left + area.Width / 2
                    ? owner.Left + owner.Width + 12 : owner.Left - Width - 12;
                Left = Math.Min(area.Right - Width, Math.Max(area.Left, side));
                Top = Math.Min(area.Bottom - Height, area.Top +
                    (Left < owner.Left + owner.Width && Left + Width > owner.Left ? owner.Height + 8 : 12));
                buttonStyle = (Style)owner.root.Resources[typeof(Button)];
                var contents = new StackPanel();
                Content = new Border {
                    Background = (Brush)owner.root.Resources["Glass"],
                    BorderBrush = (Brush)owner.root.Resources["GlassEdge"],
                    BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(18),
                    Padding = new Thickness(21, 17, 21, 16),
                    Child = new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = contents }
                };
                var title = new TextBlock { Text = Title, FontWeight = FontWeights.SemiBold, FontSize = 18,
                    Cursor = Cursors.SizeAll, Background = Brushes.Transparent };
                title.MouseLeftButtonDown += delegate { DragMove(); };
                contents.Children.Add(title);
                contents.Children.Add(new TextBlock { Text = "拖动滑块实时预览，取消可还原本次调整。", Foreground = muted,
                    FontSize = 12, Margin = new Thickness(0, 5, 0, 3) });
                var tabs = new UniformGrid { Columns = 2, Margin = new Thickness(0, 10, 0, 0) };
                layoutTab = new Button { Content = "位置与时间", Style = buttonStyle };
                readingTab = new Button { Content = "阅读外观", Style = buttonStyle };
                layoutTab.Click += delegate { SelectPage(false); };
                readingTab.Click += delegate { SelectPage(true); };
                tabs.Children.Add(layoutTab);
                tabs.Children.Add(readingTab);
                contents.Children.Add(tabs);
                contents.Children.Add(layout);
                contents.Children.Add(reading);
                SelectPage(false);
                var dock = new DockPanel { Margin = new Thickness(0, 12, 0, 0) };
                dock.Children.Add(new TextBlock { Text = "停靠边缘", VerticalAlignment = VerticalAlignment.Center,
                    Margin = new Thickness(0, 0, 12, 0) });
                dock.Children.Add(edges);
                layout.Children.Add(dock);
                AddEdge("top", "顶部");
                AddEdge("bottom", "底部");
                AddEdge("left", "左侧");
                AddEdge("right", "右侧");
                SelectEdge(initial.Edge);
                position = AddSlider(layout, "沿边位置", 0, 100, 1, initial.Position, delegate(double v) {
                    return v == 50 ? "居中  ·  50%" : v.ToString("0") + "%";
                });
                // Keep existing dimensions when only editing appearance on a smaller monitor.
                double maxWidth = Math.Min(1200, Math.Max(initial.Width, area.Width));
                double maxHeight = Math.Min(900, Math.Max(initial.Height, area.Height));
                width = AddSlider(layout, "展开宽度", 360, maxWidth, 1, initial.Width, Pixels);
                height = AddSlider(layout, "展开高度", 250, maxHeight, 1, initial.Height, Pixels);
                hoverMs = AddSlider(layout, "悬停展开时间", 100, 2000, 50, initial.HoverMs, Seconds);
                leaveMs = AddSlider(layout, "移开收起时间", 0, 5000, 50, initial.LeaveMs, Seconds);
                fontSize = AddSlider(reading, "正文字号", 11, 32, 1, initial.FontSize, Pixels);
                lineGap = AddSlider(reading, "行间距", 0, 24, 1, initial.LineGap, Pixels);
                transparency = AddSlider(reading, "背景透明度", 0, 85, 1, initial.Transparency,
                    delegate(double v) { return v.ToString("0") + "%"; });
                blur = AddSlider(reading, "背景模糊", 0, 100, 1, initial.Blur,
                    delegate(double v) { return v == 0 ? "关闭" : v.ToString("0") + "%"; });
                blur.ToolTip = "调节系统模糊层的混合强度。系统不支持时保留原有透明背景。";

                var actions = new DockPanel { Margin = new Thickness(0, 21, 0, 0), LastChildFill = false };
                reset = ActionButton("恢复默认", Dock.Left, actions);
                save = ActionButton("保存", Dock.Right, actions);
                save.Background = accent;
                save.Foreground = mint;
                save.IsDefault = true;
                cancel = ActionButton("取消", Dock.Right, actions);
                cancel.IsCancel = true;
                contents.Children.Add(actions);
                reset.Click += delegate {
                    var defaults = new DisplaySettings();
                    SelectEdge(defaults.Edge);
                    position.Value = defaults.Position;
                    width.Value = defaults.Width;
                    height.Value = defaults.Height;
                    hoverMs.Value = defaults.HoverMs;
                    leaveMs.Value = defaults.LeaveMs;
                    fontSize.Value = defaults.FontSize;
                    lineGap.Value = defaults.LineGap;
                    transparency.Value = defaults.Transparency;
                    blur.Value = defaults.Blur;
                };
                cancel.Click += delegate { DialogResult = false; };
                save.Click += delegate {
                    try { Save(Values()); }
                    catch (Exception) {
                        MessageBox.Show(this, "无法保存显示设置。请检查本机数据目录的写入权限。", Title);
                        return;
                    }
                    if (Preview != null) Preview(Values());
                    DialogResult = true;
                };
            }

            DisplaySettings Values()
            {
                return new DisplaySettings { Monitor = monitor, Hotkey = hotkey, Edge = edge, Position = position.Value, Width = (int)width.Value,
                    Height = (int)height.Value, HoverMs = (int)hoverMs.Value, LeaveMs = (int)leaveMs.Value,
                    FontSize = (int)fontSize.Value, LineGap = (int)lineGap.Value, Transparency = (int)transparency.Value,
                    Blur = (int)blur.Value };
            }

            void AddEdge(string value, string label)
            {
                var button = new Button { Content = label, Tag = value, Style = buttonStyle };
                button.Click += delegate { SelectEdge(value); };
                edges.Children.Add(button);
            }

            void SelectEdge(string value)
            {
                edge = value;
                foreach (Button button in edges.Children)
                {
                    bool selected = (string)button.Tag == value;
                    button.Background = selected ? accent : Brushes.Transparent;
                    button.Foreground = selected ? mint : muted;
                }
                if (Preview != null) Preview(Values());
            }

            void SelectPage(bool showReading)
            {
                layout.Visibility = ShowIf(!showReading);
                reading.Visibility = ShowIf(showReading);
                layoutTab.Background = showReading ? Brushes.Transparent : accent;
                layoutTab.Foreground = showReading ? muted : mint;
                readingTab.Background = showReading ? accent : Brushes.Transparent;
                readingTab.Foreground = showReading ? mint : muted;
                Height = Math.Min(showReading ? ReadingHeight : LayoutHeight, MaxHeight);
            }

            static string Pixels(double value) { return value.ToString("0") + " 像素"; }
            static string Seconds(double value) { return value == 0 ? "立即" : (value / 1000).ToString("0.##") + " 秒"; }

            Slider AddSlider(StackPanel contents, string label, double min, double max, double step, double initial,
                             Func<double, string> format)
            {
                var row = new Grid { Margin = new Thickness(0, 15, 0, 4) };
                row.Children.Add(new TextBlock { Text = label });
                var value = new TextBlock { Foreground = mint, HorizontalAlignment = HorizontalAlignment.Right };
                row.Children.Add(value);
                contents.Children.Add(row);
                var slider = new Slider { Minimum = min, Maximum = Math.Max(min, max), TickFrequency = step,
                    SmallChange = step, LargeChange = step * 5, IsSnapToTickEnabled = true, IsMoveToPointEnabled = true,
                    Cursor = Cursors.Hand, Value = initial, Height = 24 };
                AutomationProperties.SetName(slider, label);
                value.Text = format(slider.Value);
                slider.ValueChanged += delegate {
                    value.Text = format(slider.Value);
                    if (Preview != null) Preview(Values());
                };
                contents.Children.Add(slider);
                return slider;
            }

            Button ActionButton(string label, Dock side, DockPanel parent)
            {
                var button = new Button { Content = label, Style = buttonStyle, Padding = new Thickness(14, 0, 14, 0) };
                DockPanel.SetDock(button, side);
                parent.Children.Add(button);
                return button;
            }
        }
    }
}
