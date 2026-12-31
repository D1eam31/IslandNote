using System;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Media;

namespace IslandNote
{
    internal sealed partial class Island
    {
        readonly Backdrop backdrop = new Backdrop();
        Border glass;
        LinearGradientBrush rim;
        bool tinted;

        void SetupBackdrop()
        {
            glass = Get<Border>("Shell");
            rim = ((LinearGradientBrush)glass.BorderBrush).Clone();
            glass.BorderBrush = rim;
            glass.MouseMove += delegate(object sender, System.Windows.Input.MouseEventArgs e) {
                if (!backdrop.Visible || dragging || glass.ActualWidth <= 0) return;
                double x = e.GetPosition(glass).X / glass.ActualWidth;
                rim.StartPoint = new Point(.08 + x * .66, 0);
                rim.EndPoint = new Point(.92 - x * .66, 1);
            };
            glass.IsVisibleChanged += delegate { SyncBackdrop(); };
            glass.SizeChanged += delegate { SyncBackdrop(); };
            LocationChanged += delegate { SyncBackdrop(); };
            Activated += delegate { SyncBackdrop(); };
            Closed += delegate { backdrop.Dispose(); };
        }

        void SyncBackdrop()
        {
            IntPtr hwnd = new WindowInteropHelper(this).Handle;
            if ((!expanded && !shrinking) || !glass.IsVisible || hwnd == IntPtr.Zero || PresentationSource.FromVisual(glass) == null || preferences.Blur == 0 ||
                glass.ActualWidth < 2 || glass.ActualHeight < 2 || SystemParameters.HighContrast)
                backdrop.Hide();
            else
            {
                var start = glass.PointToScreen(new Point());
                var end = glass.PointToScreen(new Point(glass.ActualWidth, glass.ActualHeight));
                double scale = (end.X - start.X) / glass.ActualWidth;
                backdrop.Show(hwnd, start, end, (int)Math.Round(2 * glass.CornerRadius.TopLeft * scale), preferences.Blur);
            }
            if (tinted == backdrop.Visible && glass.Background.Opacity == 1 - preferences.Transparency / 100.0)
                return;
            tinted = backdrop.Visible;
            var brush = ((LinearGradientBrush)root.Resources["Glass"]).Clone();
            if (tinted)
                foreach (var stop in brush.GradientStops)
                {
                    Color c = stop.Color;
                    c.A = (byte)(c.A * .72);
                    stop.Color = c;
                }
            brush.Opacity = 1 - preferences.Transparency / 100.0;
            glass.Background = brush;
        }

        // A separate click-through popup lets DWM mix its fixed-radius blur with
        // the scene independently of the WPF tint, controls and text.
        sealed class Backdrop : IDisposable
        {
            [StructLayout(LayoutKind.Sequential)]
            struct Accent { internal int State, Flags, Color, Animation; }
            [StructLayout(LayoutKind.Sequential)]
            struct Attribute { internal int Key; internal IntPtr Data, Size; }
            [DllImport("user32", CharSet = CharSet.Unicode)]
            static extern IntPtr CreateWindowEx(int ex, string cls, string title, uint style, int x, int y,
                int w, int h, IntPtr parent, IntPtr menu, IntPtr instance, IntPtr param);
            [DllImport("user32")] static extern bool DestroyWindow(IntPtr window);
            [DllImport("user32")] static extern bool ShowWindow(IntPtr window, int command);
            [DllImport("user32")] static extern bool SetWindowCompositionAttribute(IntPtr window, ref Attribute attr);
            [DllImport("user32")] static extern bool SetLayeredWindowAttributes(IntPtr window, uint key, byte alpha, int flags);
            [DllImport("user32")] static extern bool SetWindowPos(IntPtr window, IntPtr after, int x, int y, int w, int h, int flags);
            [DllImport("user32")] static extern int SetWindowRgn(IntPtr window, IntPtr region, bool repaint);
            [DllImport("gdi32")] static extern IntPtr CreateRoundRectRgn(int left, int top, int right, int bottom, int w, int h);
            [DllImport("gdi32")] static extern bool DeleteObject(IntPtr region);

            IntPtr window;
            int width, height, radius;
            bool unavailable;
            internal bool Visible { get; private set; }

            bool Create(IntPtr above)
            {
                // Match the island's topmost flag. White is keyed out below so
                // the native STATIC fill never obscures the compositor's blur.
                int style = 0x080800a0 | (GetStyle(above, ExtendedStyle) & 8);
                window = CreateWindowEx(style, "STATIC", "", 0x80000006, 0, 0, 1, 1,
                    IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero);
                if (window == IntPtr.Zero) return false;
                var attr = new Attribute { Key = 19, Size = new IntPtr(Marshal.SizeOf(typeof(Accent))) };
                attr.Data = Marshal.AllocHGlobal(attr.Size);
                try
                {
                    // Apply the rounded window region to the compositor's blur too.
                    Marshal.StructureToPtr(new Accent { State = 3, Flags = 0x10, Color = 0x01000000 }, attr.Data, false);
                    return SetWindowCompositionAttribute(window, ref attr);
                }
                catch (EntryPointNotFoundException) { return false; }
                catch (DllNotFoundException) { return false; }
                finally { Marshal.FreeHGlobal(attr.Data); }
            }

            internal void Show(IntPtr above, Point start, Point end, int diameter, int strength)
            {
                if (unavailable) return;
                if (window == IntPtr.Zero && !Create(above)) { Dispose(); return; }
                int x = (int)Math.Round(start.X), y = (int)Math.Round(start.Y);
                int w = (int)Math.Round(end.X) - x, h = (int)Math.Round(end.Y) - y;
                if (w < 2 || h < 2) { Hide(); return; }
                if (width != w || height != h || radius != diameter)
                {
                    IntPtr region = CreateRoundRectRgn(0, 0, w + 1, h + 1, diameter, diameter);
                    if (region == IntPtr.Zero || SetWindowRgn(window, region, true) == 0)
                    {
                        if (region != IntPtr.Zero) DeleteObject(region);
                        Dispose();
                        return;
                    }
                    width = w; height = h; radius = diameter;
                }
                if (!SetLayeredWindowAttributes(window, 0x00ffffff, (byte)((255 * strength + 50) / 100), 3) ||
                    !SetWindowPos(window, above, x, y, w, h, 0x50))
                    Dispose();
                else Visible = true;
            }

            internal void Hide()
            {
                if (Visible) ShowWindow(window, 0);
                Visible = false;
            }

            public void Dispose()
            {
                Hide();
                if (window != IntPtr.Zero) DestroyWindow(window);
                window = IntPtr.Zero;
                unavailable = true;
            }
        }
    }
}
