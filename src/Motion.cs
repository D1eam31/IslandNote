using System;
using System.Windows;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Threading;

namespace IslandNote
{
    internal sealed partial class Island
    {
        const double SmallWidth = 166, SmallHeight = 38;
        readonly DispatcherTimer hover = Timer(90), leave = Timer(340);
        bool expanded, pinned, dragging, menuOpen;
        double grabOffset;

        void SetupMotion()
        {
            PositionWindow();
            SystemParameters.StaticPropertyChanged += SystemChanged;
            hover.Tick += delegate {
                hover.Stop();
                if (hit.IsMouseOver) Expand();
            };
            leave.Tick += delegate {
                if (pinned || hit.IsMouseOver || !expanded) { leave.Stop(); return; }
                if (modal || menuOpen || dragging || Mouse.Captured != null) return;
                leave.Stop();
                Collapse();
            };
            hit.MouseEnter += delegate {
                leave.Stop();
                if (!expanded) hover.Start();
            };
            hit.MouseLeave += delegate {
                hover.Stop(); ScheduleClose();
            };
            mini.MouseLeftButtonDown += delegate(object s, MouseButtonEventArgs e) {
                Expand(); e.Handled = true;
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
                Rect area = SystemParameters.WorkArea;
                double travel = area.Width - Width;
                if (travel <= 0) return;
                book.Position = Math.Min(1, Math.Max(0, (Left - area.Left + e.GetPosition(this).X - grabOffset) / travel));
                Left = area.Left + travel * book.Position;
            };
            handle.MouseLeftButtonUp += delegate { handle.ReleaseMouseCapture(); };
            handle.LostMouseCapture += delegate { dragging = false; Changed(); ScheduleClose(); };
        }

        void SystemChanged(object sender, System.ComponentModel.PropertyChangedEventArgs e)
        {
            if (e.PropertyName == "WorkArea" || e.PropertyName == "PrimaryScreenWidth")
                Dispatcher.BeginInvoke(new Action(PositionWindow));
        }

        void CenterIsland() { book.Position = .5; PositionWindow(); Changed(); }

        void PositionWindow()
        {
            Rect area = SystemParameters.WorkArea;
            Width = Math.Min(466, area.Width);
            Height = Math.Min(365, area.Height);
            Left = area.Left + (area.Width - Width) * book.Position;
            Top = area.Top;
            panel.Width = Width - 2;
            panel.Height = Height - 7;
            if (expanded) ResizeIsland(true, false);
        }

        void StopMotion()
        {
            SystemParameters.StaticPropertyChanged -= SystemChanged;
            hover.Stop(); leave.Stop();
        }

        void ScheduleClose()
        {
            if (!expanded || pinned || hit.IsMouseOver) return;
            leave.Stop(); leave.Start();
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
            int ms = animate && SystemParameters.ClientAreaAnimation ? (open ? 210 : 165) : 0;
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
            ResizeIsland(false, true);
        }

        public void Reveal()
        {
            Expand();
            SetPin(true);
            Activate();
        }
    }
}
