using System;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows;
using System.Windows.Interop;

namespace IslandNote
{
    internal sealed partial class Island
    {
        [StructLayout(LayoutKind.Sequential)]
        struct NativePoint { internal int X, Y; }
        [StructLayout(LayoutKind.Sequential)]
        struct NativeRect { internal int Left, Top, Right, Bottom; }

        [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
        [DllImport("user32.dll")] static extern IntPtr GetShellWindow();
        [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hwnd);
        [DllImport("user32.dll")] static extern bool IsIconic(IntPtr hwnd);
        [DllImport("user32.dll")] static extern bool IsZoomed(IntPtr hwnd);
        [DllImport("user32.dll")] static extern bool GetClientRect(IntPtr hwnd, out NativeRect rect);
        [DllImport("user32.dll")] static extern bool ClientToScreen(IntPtr hwnd, ref NativePoint point);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        static extern int GetClassName(IntPtr hwnd, StringBuilder buffer, int length);

        static bool CoversMonitor(string windowClass, bool maximized, int style, Rect client, Rect screen)
        {
            const int caption = 0x00c00000;
            if (windowClass == "Progman" || windowClass == "WorkerW" || windowClass == "Shell_TrayWnd" ||
                windowClass == "Shell_SecondaryTrayWnd" || (maximized && (style & caption) == caption))
                return false;
            // Check the client area, not the resize frame of a maximized window.
            return client.Left <= screen.Left + 1 && client.Top <= screen.Top + 1 &&
                client.Right >= screen.Right - 1 && client.Bottom >= screen.Bottom - 1;
        }

        bool ForegroundFullscreen()
        {
            IntPtr foreground = GetForegroundWindow();
            IntPtr island = new WindowInteropHelper(this).Handle;
            if (foreground == IntPtr.Zero || foreground == island || foreground == GetShellWindow() ||
                !IsWindowVisible(foreground) || IsIconic(foreground)) return false;
            var name = new StringBuilder(256);
            NativeRect client;
            var origin = new NativePoint();
            if (GetClassName(foreground, name, name.Capacity) == 0 || !GetClientRect(foreground, out client) ||
                !ClientToScreen(foreground, ref origin)) return false;
            var toDip = HwndSource.FromHwnd(island).CompositionTarget.TransformFromDevice;
            Rect bounds = new Rect(toDip.Transform(new Point(origin.X, origin.Y)),
                toDip.Transform(new Point(origin.X + client.Right, origin.Y + client.Bottom)));
            return CoversMonitor(name.ToString(), IsZoomed(foreground), GetStyle(foreground, -16),
                bounds, CurrentDisplay().Bounds);
        }

        Func<bool> fullscreen;
        bool suppressed;
        long nextCheck;
        bool ProtectedInteraction
        {
            get { return pinned || editing || searching || modal || menuOpen || dragging || System.Windows.Input.Mouse.Captured != null; }
        }

        bool AvoidFullscreen(bool force)
        {
            long now = clock.ElapsedMilliseconds;
            if (!force && now < nextCheck) return suppressed;
            nextCheck = now + 180;
            bool hide = !ProtectedInteraction && fullscreen();
            if (suppressed == hide) return hide;
            suppressed = hide;
            if (hide)
            {
                if (expanded) Collapse(false);
                else RestAtEdge();
            }
            else if (!expanded) RestAtEdge();
            return hide;
        }
    }
}
