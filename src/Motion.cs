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
        const double HintWidth = 4, HintHeight = 64, SideTrigger = 6;
        readonly DispatcherTimer pointer = Timer(32), hover = Timer(400), leave = Timer(300);
        readonly System.Diagnostics.Stopwatch clock = System.Diagnostics.Stopwatch.StartNew();
        Point lastPoint;
        long sampledAt = -1, settleUntil;
        bool shrinking;
        sealed class DisplayTarget
        {
            internal readonly string Name;
            internal readonly Rect Bounds, Area;
            internal readonly bool Primary;

            internal DisplayTarget(string name, Rect bounds, Rect area, bool primary)
            {
                Name = name; Bounds = bounds; Area = area; Primary = primary;
            }
        }

        // The manifest selects system DPI awareness. Convert the entire virtual
        // desktop, including negative origins, to the same units as WPF Left/Top.
        static DisplayTarget[] ReadDisplays()
        {
            var screens = System.Windows.Forms.Screen.AllScreens;
            using (var graphics = System.Drawing.Graphics.FromHwnd(IntPtr.Zero))
            {
                double sx = 96.0 / graphics.DpiX, sy = 96.0 / graphics.DpiY;
                Func<System.Drawing.Rectangle, Rect> convert = r =>
                    new Rect(r.X * sx, r.Y * sy, r.Width * sx, r.Height * sy);
                return Array.ConvertAll(screens, screen => new DisplayTarget(screen.DeviceName,
                    convert(screen.Bounds), convert(screen.WorkingArea), screen.Primary));
            }
        }

        DisplayTarget[] displays = ReadDisplays();

        DisplayTarget CurrentDisplay()
        {
            return Array.Find(displays, d => String.Equals(d.Name, preferences.Monitor, StringComparison.OrdinalIgnoreCase))
                ?? Array.Find(displays, d => d.Primary) ?? displays[0];
        }

        DisplayTarget DisplayAt(Point p)
        {
            // Use full bounds for monitor selection even over a taskbar.
            return Array.Find(displays, d => p.X >= d.Bounds.Left && p.X < d.Bounds.Right &&
                p.Y >= d.Bounds.Top && p.Y < d.Bounds.Bottom) ?? CurrentDisplay();
        }
        readonly TranslateTransform anchor = new TranslateTransform();
        DisplaySettings preferences;
        bool expanded, pinned, dragging, menuOpen, waitForExit;
        Func<Point> cursorPosition;
        Point grabOffset;
        bool dragMoved;
        FrameworkElement sideHint;

        // The preview is purely visual. Let clicks on underlying browser tabs through
        // until the dwell has completed. The side hint is also click-through.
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

        // Anchor the expanded panel, the preview, and the side hint to the
        // same fraction of available travel, so each stays inside its parent.
        double AnchorX
        {
            get { return preferences.OnSide ? (preferences.Edge == "left" ? 0 : 1) : preferences.Position / 100; }
        }

        double AnchorY
        {
            get { return preferences.OnSide ? preferences.Position / 100 : (preferences.Edge == "top" ? 0 : 1); }
        }

        Rect Capsule(bool trigger)
        {
            double w = Math.Min(Width, trigger && preferences.OnSide ? SideTrigger : SmallWidth);
            double h = Math.Min(Height, preferences.OnSide ? HintHeight : (trigger ? EdgeHeight : SmallHeight));
            return new Rect((Width - w) * AnchorX, (Height - h) * AnchorY, w, h);
        }

        bool OverCapsule(Point point, bool trigger)
        {
            Rect bounds = Capsule(trigger);
            return point.X >= bounds.Left && point.X < bounds.Right && point.Y >= bounds.Top && point.Y < bounds.Bottom;
        }

        void AlignCapsule()
        {
            // The XAML starts at top center. Keep the docked edge fixed as the panel grows.
            anchor.X = (Width - hit.ActualWidth) * (AnchorX - .5);
            anchor.Y = (Height - hit.ActualHeight) * AnchorY;
            SyncBackdrop();
        }

        void RestAtEdge()
        {
            hover.Stop();
            if (shrinking) ResizeIsland(false, false);
            hit.Visibility = Visibility.Collapsed;
            sideHint.Visibility = ShowIf(preferences.OnSide && !suppressed);
            if (!preferences.OnSide || suppressed) { Hide(); return; }
            PassThrough(true);
            if (!IsVisible) Show();
        }

        // Only fast arrivals need a pause. The configured dwell still begins at preview.
        bool Settled(Point point, long now)
        {
            long elapsed = now - sampledAt;
            if (sampledAt >= 0 && elapsed > 0 && elapsed < 200 &&
                (point - lastPoint).Length > Math.Max(10, elapsed * 1.05))
                settleUntil = now + 105;
            sampledAt = now;
            lastPoint = point;
            return now >= settleUntil;
        }

        void FollowPointer()
        {
            if (AvoidFullscreen(false) || shrinking) return;
            if (expanded) { ScheduleClose(); return; }
            Point point = cursorPosition();
            bool steady = Settled(point, clock.ElapsedMilliseconds);
            if (hover.IsEnabled)
            {
                if (!steady || !OverCapsule(point, false)) RestAtEdge();
                return;
            }
            if (!OverCapsule(point, true)) { waitForExit = false; return; }
            if (waitForExit || !steady || AvoidFullscreen(true)) return;
            PassThrough(true);
            sideHint.Visibility = Visibility.Collapsed;
            hit.Visibility = Visibility.Visible;
            if (!IsVisible) Show();
            hover.Start();
        }

        void StartHidden(object sender, RoutedEventArgs e)
        {
            Loaded -= StartHidden;
            if (!expanded && !AvoidFullscreen(true)) RestAtEdge();
            pointer.Start();
        }

        void SetupMotion()
        {
            preferences = store.LoadSettings(book.Position);
            fullscreen = ForegroundFullscreen;
            sideHint = Get<FrameworkElement>("SideHint");
            hit.RenderTransform = anchor;
            hit.SizeChanged += delegate { AlignCapsule(); };
            PositionWindow();
            cursorPosition = PointerInWindow;
            hit.Visibility = Visibility.Collapsed;
            Loaded += StartHidden;
            SystemParameters.StaticPropertyChanged += SystemChanged;
            Microsoft.Win32.SystemEvents.DisplaySettingsChanged += DisplaysChanged;
            pointer.Tick += delegate { FollowPointer(); };
            hover.Tick += delegate {
                hover.Stop();
                Point point = cursorPosition();
                if (OverCapsule(point, false) && Settled(point, clock.ElapsedMilliseconds) && !AvoidFullscreen(true)) Expand();
                else RestAtEdge();
            };
            leave.Tick += delegate {
                leave.Stop();
                if (ShouldClose()) Collapse();
            };
            Btn("Pin").Click += delegate { SetPin(!pinned); };
            var handle = Get<FrameworkElement>("Handle");
            handle.MouseLeftButtonDown += delegate(object sender, MouseButtonEventArgs e) {
                if (e.ClickCount == 2) { CenterIsland(); return; }
                grabOffset = cursorPosition();
                dragMoved = false;
                dragging = handle.CaptureMouse();
                if (dragging) leave.Stop();
            };
            handle.MouseMove += delegate(object sender, MouseEventArgs e) {
                if (!dragging || e.LeftButton != MouseButtonState.Pressed) return;
                MoveHandle(false);
            };
            handle.MouseLeftButtonUp += delegate {
                if (!dragging) return;
                MoveHandle(true);
                handle.ReleaseMouseCapture();
            };
            handle.LostMouseCapture += delegate {
                dragging = false;
                if (dragMoved) { PositionWindow(); UpdateStatus(); }
                ScheduleClose();
            };
        }

        static string NearestEdge(Rect area, Point cursor)
        {
            double left = cursor.X - area.Left, right = area.Right - cursor.X;
            double top = cursor.Y - area.Top, bottom = area.Bottom - cursor.Y;
            if (Math.Min(top, bottom) <= Math.Min(left, right)) return top <= bottom ? "top" : "bottom";
            return left <= right ? "left" : "right";
        }

        void MoveHandle(bool release)
        {
            Point point = cursorPosition();
            Vector delta = point - grabOffset;
            if (!dragMoved && Math.Abs(delta.X) < SystemParameters.MinimumHorizontalDragDistance &&
                Math.Abs(delta.Y) < SystemParameters.MinimumVerticalDragDistance) return;
            dragMoved = true;
            var cursor = new Point(Left + point.X, Top + point.Y);
            var target = DisplayAt(cursor);
            Rect area = target.Area;
            string edge = NearestEdge(area, cursor);
            FitPanel(area);
            Left = Math.Max(area.Left, Math.Min(area.Right - Width, cursor.X - grabOffset.X));
            Top = Math.Max(area.Top, Math.Min(area.Bottom - Height, cursor.Y - grabOffset.Y));
            if (!release)
            {
                toastTimer.Stop();
                if (!saveError) status.Text = "松开停靠到" + (edge == "left" ? "左侧" : edge == "right" ? "右侧" :
                    edge == "bottom" ? "底部" : "顶部");
                return;
            }
            preferences.Monitor = target.Name;
            preferences.Edge = edge;
            double travel = preferences.OnSide ? area.Height - Height : area.Width - Width;
            double distance = preferences.OnSide ? Top - area.Top : Left - area.Left;
            preferences.Position = travel > 0 ? 100 * distance / travel : 50;
            PersistPosition();
        }

        void SystemChanged(object sender, System.ComponentModel.PropertyChangedEventArgs e)
        {
            if (e.PropertyName == "WorkArea" || e.PropertyName == "PrimaryScreenWidth" || e.PropertyName == "PrimaryScreenHeight")
                DisplaysChanged(sender, e);
        }

        void DisplaysChanged(object sender, EventArgs e)
        {
            Dispatcher.BeginInvoke(new Action(delegate {
                if (!pointer.IsEnabled) return;
                displays = ReadDisplays();
                if (!dragging) PositionWindow();
            }));
        }

        void PersistPosition()
        {
            try { store.SaveSettings(preferences); }
            catch (Exception) { Toast("未能保存显示位置"); }
        }

        void CenterIsland() { preferences.Edge = "top"; preferences.Position = 50; PositionWindow(); PersistPosition(); }

        void FitPanel(Rect area)
        {
            double w = Math.Min(preferences.Width, area.Width);
            double h = Math.Min(preferences.Height, area.Height);
            if (Width == w && Height == h) return;
            Width = w;
            Height = h;
            panel.Width = Math.Max(0, Width - 2);
            panel.Height = Math.Max(0, Height - 7);
            if (dragging) ResizeIsland(true, false);
        }

        void PositionWindow()
        {
            sampledAt = -1;
            nextCheck = settleUntil = 0;
            Rect area = CurrentDisplay().Area;
            hover.Interval = TimeSpan.FromMilliseconds(preferences.HoverMs);
            leave.Interval = TimeSpan.FromMilliseconds(preferences.LeaveMs);
            ApplyAppearance();
            FitPanel(area);
            Left = area.Left + (area.Width - Width) * AnchorX;
            Top = area.Top + (area.Height - Height) * AnchorY;
            sideHint.HorizontalAlignment = preferences.Edge == "right" ? HorizontalAlignment.Right : HorizontalAlignment.Left;
            sideHint.Width = HintWidth;
            sideHint.Height = Math.Min(HintHeight, Height);
            sideHint.Margin = new Thickness(0, Capsule(true).Top, 0, 0);
            Get<FrameworkElement>("Arrow").RenderTransform = new RotateTransform(
                preferences.Edge == "left" ? -90 : preferences.Edge == "right" ? 90 : preferences.Edge == "bottom" ? 180 : 0);
            Get<FrameworkElement>("Shell").Margin = preferences.Edge == "bottom"
                ? new Thickness(0, 0, 0, 5) : new Thickness(0, 5, 0, 0);
            AlignCapsule();
            ResizeIsland(expanded, false);
            if (!expanded && pointer.IsEnabled) RestAtEdge();
        }

        void StopMotion()
        {
            SystemParameters.StaticPropertyChanged -= SystemChanged;
            Microsoft.Win32.SystemEvents.DisplaySettingsChanged -= DisplaysChanged;
            pointer.Stop(); hover.Stop(); leave.Stop();
        }

        bool ShouldClose()
        {
            return expanded && !ProtectedInteraction && !new Rect(0, 0, Width, Height).Contains(cursorPosition());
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

        static void Animate(FrameworkElement item, DependencyProperty property, double target, int ms, EventHandler completed)
        {
            double from = (double)item.GetValue(property);
            item.BeginAnimation(property, null);
            item.SetValue(property, target);
            if (ms <= 0) return;
            var curve = new DoubleAnimationUsingKeyFrames { FillBehavior = FillBehavior.Stop };
            curve.KeyFrames.Add(new LinearDoubleKeyFrame(from, KeyTime.FromTimeSpan(TimeSpan.Zero)));
            // A small rebound inside the window bounds keeps the glass rim unclipped.
            var ease = new CubicEase { EasingMode = EasingMode.EaseOut };
            curve.KeyFrames.Add(new EasingDoubleKeyFrame(target, KeyTime.FromTimeSpan(TimeSpan.FromMilliseconds(ms * .70)), ease));
            curve.KeyFrames.Add(new EasingDoubleKeyFrame(target + (from - target) * .018,
                KeyTime.FromTimeSpan(TimeSpan.FromMilliseconds(ms * .85)), ease));
            curve.KeyFrames.Add(new EasingDoubleKeyFrame(target, KeyTime.FromTimeSpan(TimeSpan.FromMilliseconds(ms)), ease));
            if (completed != null) curve.Completed += completed;
            item.BeginAnimation(property, curve);
        }

        void ResizeIsland(bool open, bool animate)
        {
            int ms = animate && SystemParameters.ClientAreaAnimation ? (open ? 220 : 170) : 0;
            shrinking = !open && ms > 0;
            Rect compact = Capsule(false);
            Animate(hit, WidthProperty, open ? Width : compact.Width, ms, null);
            Animate(hit, HeightProperty, open ? Height : compact.Height, ms, delegate {
                if (!open && shrinking) { shrinking = false; RestAtEdge(); }
            });
            mini.Visibility = ShowIf(!open);
            panel.Visibility = ShowIf(open && !searching);
            FrameworkElement showing = open ? panel : mini;
            showing.BeginAnimation(OpacityProperty, null);
            showing.Opacity = 1;
            if (ms > 0) showing.BeginAnimation(OpacityProperty,
                new DoubleAnimation(0, 1, TimeSpan.FromMilliseconds(ms * .72)) { FillBehavior = FillBehavior.Stop });
        }

        void Expand()
        {
            hover.Stop();
            if (expanded) return;
            suppressed = false;
            nextCheck = 0;
            expanded = true;
            PassThrough(false);
            sideHint.Visibility = Visibility.Collapsed;
            hit.Visibility = Visibility.Visible;
            if (!IsVisible) Show();
            ResizeIsland(true, true);
            SyncBackdrop();
            RestoreOffset();
            ScheduleClose();
        }

        void Collapse(bool animate = true)
        {
            if (pinned || !expanded || modal || menuOpen || searching) return;
            leave.Stop();
            expanded = false;
            Finish();
            Flush();
            waitForExit = OverCapsule(cursorPosition(), true);
            PassThrough(true);
            ResizeIsland(false, animate);
            SyncBackdrop();
            if (!shrinking) RestAtEdge();
        }

        public void Reveal()
        {
            Expand();
            SetPin(true);
            Activate();
        }
    }
}
