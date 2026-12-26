using System;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Threading;

namespace IslandNote
{
    internal sealed partial class Island
    {
        const double SmallWidth = 166, SmallHeight = 38, EdgeHeight = 3;
        readonly DispatcherTimer pointer = Timer(32), hover = Timer(400), leave = Timer(300);
        Func<Rect> workArea = delegate { return SystemParameters.WorkArea; };
        readonly TranslateTransform anchor = new TranslateTransform();
        DisplaySettings preferences;
        bool expanded, pinned, dragging, menuOpen, waitForExit;
        Func<Point> cursorPosition;
        double grabOffset;

        // The preview is purely visual. Let clicks on underlying browser tabs through
        // until the dwell has completed. The idle window is hidden completely.
        const int ExtendedStyle = -20, TransparentStyle = 0x20;
        [DllImport("user32.dll", EntryPoint = "GetWindowLongW")]
        static extern int GetStyle(IntPtr window, int index);
        [DllImport("user32.dll", EntryPoint = "SetWindowLongW")]
        static extern int SetStyle(IntPtr window, int index, int style);

        void PassThrough(bool enabled)
        {
            IntPtr hwnd = new WindowInteropHelper(this).Handle;
            int current = GetStyle(hwnd, ExtendedStyle);
            SetStyle(hwnd, ExtendedStyle, enabled ? current | TransparentStyle : current & ~TransparentStyle);
        }

        Point PointerInWindow()
        {
            var p = System.Windows.Forms.Cursor.Position;
            var source = HwndSource.FromHwnd(new WindowInteropHelper(this).Handle);
            Point screen = source.CompositionTarget.TransformFromDevice.Transform(new Point(p.X, p.Y));
            return new Point(screen.X - Left, screen.Y - Top);
        }

        bool OverCapsule(Point point, double height)
        {
            double left = (Width - SmallWidth) * preferences.Position / 100;
            return point.Y >= 0 && point.Y < height && point.X >= left && point.X < left + SmallWidth;
        }

        void AlignCapsule()
        {
            // The hit area is centered in the window by XAML. Keep the same
            // fraction of available screen width at each frame of expansion.
            anchor.X = (Width - hit.ActualWidth) * (preferences.Position - 50) / 100;
        }

        void FollowPointer()
        {
            if (expanded) { ScheduleClose(); return; }
            Point point = cursorPosition();
            if (hover.IsEnabled)
            {
                if (!OverCapsule(point, SmallHeight))
                {
                    hover.Stop();
                    Hide();
                }
                return;
            }
            if (!OverCapsule(point, EdgeHeight)) { waitForExit = false; return; }
            if (waitForExit) return;
            PassThrough(true);
            Show();
            hover.Start();
        }

        void StartHidden(object sender, RoutedEventArgs e)
        {
            Loaded -= StartHidden;
            if (!expanded) Hide();
            hit.Visibility = Visibility.Visible;
            pointer.Start();
        }

        void SetupMotion()
        {
            preferences = store.LoadSettings(book.Position);
            hit.RenderTransform = anchor;
            hit.SizeChanged += delegate { AlignCapsule(); };
            PositionWindow();
            cursorPosition = PointerInWindow;
            hit.Visibility = Visibility.Collapsed;
            Loaded += StartHidden;
            SystemParameters.StaticPropertyChanged += SystemChanged;
            pointer.Tick += delegate { FollowPointer(); };
            hover.Tick += delegate {
                hover.Stop();
                if (OverCapsule(cursorPosition(), SmallHeight)) Expand();
                else Hide();
            };
            leave.Tick += delegate {
                leave.Stop();
                if (ShouldClose()) Collapse();
            };
            Btn("Pin").Click += delegate { SetPin(!pinned); };
            var handle = Get<FrameworkElement>("Handle");
            handle.MouseLeftButtonDown += delegate(object sender, MouseButtonEventArgs e) {
                if (e.ClickCount == 2) { CenterIsland(); return; }
                grabOffset = e.GetPosition(this).X;
                dragging = handle.CaptureMouse();
            };
            handle.MouseMove += delegate(object sender, MouseEventArgs e) {
                if (!dragging || e.LeftButton != MouseButtonState.Pressed) return;
                Rect area = workArea();
                double travel = area.Width - Width;
                if (travel <= 0) return;
                preferences.Position = 100 * Math.Min(1, Math.Max(0, (Left - area.Left + e.GetPosition(this).X - grabOffset) / travel));
                Left = area.Left + travel * preferences.Position / 100;
            };
            handle.MouseLeftButtonUp += delegate { handle.ReleaseMouseCapture(); };
            handle.LostMouseCapture += delegate { dragging = false; PersistPosition(); ScheduleClose(); };
        }

        void SystemChanged(object sender, System.ComponentModel.PropertyChangedEventArgs e)
        {
            if (e.PropertyName == "WorkArea" || e.PropertyName == "PrimaryScreenWidth")
                Dispatcher.BeginInvoke(new Action(PositionWindow));
        }

        void PersistPosition()
        {
            try { store.SaveSettings(preferences); }
            catch (Exception) { Toast("未能保存显示位置"); }
        }

        void CenterIsland() { preferences.Position = 50; PositionWindow(); PersistPosition(); }

        void PositionWindow()
        {
            Rect area = workArea();
            hover.Interval = TimeSpan.FromMilliseconds(preferences.HoverMs);
            leave.Interval = TimeSpan.FromMilliseconds(preferences.LeaveMs);
            ApplyAppearance();
            Width = Math.Min(preferences.Width, area.Width);
            Height = Math.Min(preferences.Height, area.Height);
            Left = area.Left + (area.Width - Width) * preferences.Position / 100;
            Top = area.Top;
            panel.Width = Width - 2;
            panel.Height = Height - 7;
            AlignCapsule();
            if (expanded) ResizeIsland(true, false);
        }

        void StopMotion()
        {
            SystemParameters.StaticPropertyChanged -= SystemChanged;
            pointer.Stop(); hover.Stop(); leave.Stop();
        }

        bool ShouldClose()
        {
            return expanded && !pinned && !modal && !menuOpen && !dragging &&
                Mouse.Captured == null && !new Rect(0, 0, Width, Height).Contains(cursorPosition());
        }

        void ScheduleClose()
        {
            if (!ShouldClose()) leave.Stop();
            else if (!leave.IsEnabled) leave.Start();
        }

        void SetPin(bool value)
        {
            pinned = value;
            Btn("Pin").Foreground = value ? (Brush)root.Resources["Mint"] : Brushes.LightGray;
            Btn("Pin").Background = value ? new SolidColorBrush(Color.FromRgb(32,56,50)) : Brushes.Transparent;
            Btn("Pin").ToolTip = value ? "取消固定" : "保持展开";
            UpdateStatus();
            if (value) leave.Stop(); else ScheduleClose();
        }

        static void Animate(FrameworkElement item, DependencyProperty property, double target, int ms)
        {
            double from = (double)item.GetValue(property);
            item.BeginAnimation(property, null);
            item.SetValue(property, target);
            if (ms <= 0 || from == target) return;
            item.BeginAnimation(property, new DoubleAnimation(from, target, TimeSpan.FromMilliseconds(ms)) {
                EasingFunction = new CubicEase { EasingMode = EasingMode.EaseOut },
                FillBehavior = FillBehavior.Stop
            });
        }

        void ResizeIsland(bool open, bool animate)
        {
            int ms = animate && SystemParameters.ClientAreaAnimation ? 120 : 0;
            Animate(hit, WidthProperty, open ? Width : SmallWidth, ms);
            Animate(hit, HeightProperty, open ? Height : SmallHeight, ms);
            mini.Visibility = ShowIf(!open);
            panel.Visibility = ShowIf(open);
            FrameworkElement showing = open ? panel : mini;
            showing.Opacity = 0;
            Animate(showing, OpacityProperty, 1, ms);
        }

        void Expand()
        {
            hover.Stop();
            if (expanded) return;
            expanded = true;
            PassThrough(false);
            if (!IsVisible) Show();
            ResizeIsland(true, true);
            RestoreOffset();
            ScheduleClose();
        }

        void Collapse()
        {
            if (pinned || !expanded || modal || menuOpen) return;
            leave.Stop();
            expanded = false;
            Finish();
            Flush();
            waitForExit = OverCapsule(cursorPosition(), EdgeHeight);
            Hide();
            ResizeIsland(false, false);
        }

        public void Reveal()
        {
            Expand();
            SetPin(true);
            Activate();
        }
    }
}
