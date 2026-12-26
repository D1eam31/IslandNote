using System;
using System.Runtime.Serialization;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;

namespace IslandNote
{
    [DataContract]
    internal sealed class DisplaySettings
    {
        [DataMember(Name = "position", IsRequired = true)] public double Position = 50;
        [DataMember(Name = "width", IsRequired = true)] public int Width = 466;
        [DataMember(Name = "height", IsRequired = true)] public int Height = 365;
        [DataMember(Name = "hover_ms", IsRequired = true)] public int HoverMs = 400;

        public DisplaySettings Normalized()
        {
            return new DisplaySettings {
                Position = Double.IsNaN(Position) ? 50 : Math.Min(100, Math.Max(0, Position)),
                Width = Math.Min(1200, Math.Max(360, Width)),
                Height = Math.Min(900, Math.Max(250, Height)),
                HoverMs = Math.Min(2000, Math.Max(100, HoverMs))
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
                var dialog = new DisplayDialog(this, workArea(), original);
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
            readonly StackPanel contents = new StackPanel();
            readonly Brush mint = new SolidColorBrush(Color.FromRgb(136, 230, 197));
            readonly Brush muted = new SolidColorBrush(Color.FromRgb(172, 181, 192));
            readonly Style buttonStyle;
            internal readonly Slider position, width, height, hoverMs;
            internal readonly Button reset, cancel, save;
            internal Action<DisplaySettings> Preview;
            internal Action<DisplaySettings> Save;

            internal DisplayDialog(Island owner, Rect area, DisplaySettings initial)
            {
                Owner = owner;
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
                Height = Math.Min(374, area.Height);
                // Keep the preview visible when possible. The title is a drag handle.
                double side = owner.Left + owner.Width / 2 < area.Left + area.Width / 2
                    ? owner.Left + owner.Width + 12 : owner.Left - Width - 12;
                Left = Math.Min(area.Right - Width, Math.Max(area.Left, side));
                Top = Math.Min(area.Bottom - Height, area.Top +
                    (Left < owner.Left + owner.Width && Left + Width > owner.Left ? owner.Height + 8 : 12));
                buttonStyle = (Style)owner.root.Resources[typeof(Button)];
                Content = new Border {
                    Background = new SolidColorBrush(Color.FromRgb(20, 22, 27)),
                    BorderBrush = new SolidColorBrush(Color.FromRgb(56, 61, 70)),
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
                position = AddSlider("顶部位置", 0, 100, 1, initial.Position, delegate(double v) {
                    return v == 50 ? "居中  ·  50%" : v.ToString("0") + "%";
                });
                width = AddSlider("展开宽度", 360, Math.Min(1200, area.Width), 1, initial.Width, Pixels);
                height = AddSlider("展开高度", 250, Math.Min(900, area.Height), 1, initial.Height, Pixels);
                hoverMs = AddSlider("悬停时间", 100, 2000, 50, initial.HoverMs,
                    delegate(double v) { return (v / 1000).ToString("0.##") + " 秒"; });

                var actions = new DockPanel { Margin = new Thickness(0, 21, 0, 0), LastChildFill = false };
                reset = ActionButton("恢复默认", Dock.Left, actions);
                save = ActionButton("保存", Dock.Right, actions);
                save.Background = new SolidColorBrush(Color.FromRgb(32, 59, 52));
                save.Foreground = mint;
                save.IsDefault = true;
                cancel = ActionButton("取消", Dock.Right, actions);
                cancel.IsCancel = true;
                contents.Children.Add(actions);
                reset.Click += delegate {
                    var defaults = new DisplaySettings();
                    position.Value = defaults.Position;
                    width.Value = defaults.Width;
                    height.Value = defaults.Height;
                    hoverMs.Value = defaults.HoverMs;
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
                return new DisplaySettings { Position = position.Value, Width = (int)width.Value,
                    Height = (int)height.Value, HoverMs = (int)hoverMs.Value };
            }

            static string Pixels(double value) { return value.ToString("0") + " 像素"; }

            Slider AddSlider(string label, double min, double max, double step, double initial,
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
