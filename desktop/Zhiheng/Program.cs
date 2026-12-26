using System.Diagnostics;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace Zhiheng;

internal static class Program
{
    [STAThread]
    private static int Main(string[] args)
    {
        ApplicationConfiguration.Initialize();
        if (args.Length != 2 || !Uri.TryCreate(args[0], UriKind.Absolute, out var site)
            || site.Scheme != Uri.UriSchemeHttp || site.Host != "127.0.0.1"
            || site.Port < 1024 || site.PathAndQuery != "/" || site.UserInfo != "" || site.Fragment != ""
            || !Path.IsPathFullyQualified(args[1]))
        {
            MessageBox.Show("请通过知衡投研快捷方式或项目内的 studio.cmd 启动。", "知衡投研");
            return 2;
        }

        // A second launch of the same local workspace brings its existing window forward.
        using var activate = new EventWaitHandle(false, EventResetMode.AutoReset,
            @"Local\Zhiheng.Show." + site.Port, out var first);
        if (!first)
        {
            activate.Set();
            return 0;
        }
        using var form = new ResearchWindow(site, args[1]);
        var listener = ThreadPool.RegisterWaitForSingleObject(activate, (_, _) =>
        {
            try
            {
                if (form.IsHandleCreated && !form.IsDisposed)
                    form.BeginInvoke(form.Present);
            }
            catch (InvalidOperationException) { /* A closing form can lose its handle. */ }
        }, null, Timeout.Infinite, false);
        try { Application.Run(form); }
        finally { listener.Unregister(null); }
        return 0;
    }
}

internal sealed class ResearchWindow : Form
{
    private readonly Uri site;
    private readonly string profile;
    private readonly WebView2 browser = new() { Dock = DockStyle.Fill, AllowExternalDrop = false };
    private readonly Label loading = new()
    {
        Text = "知衡投研    /    正在载入本机研究数据",
        TextAlign = ContentAlignment.MiddleCenter,
        ForeColor = Color.FromArgb(8, 123, 112),
        BackColor = Color.FromArgb(245, 248, 250),
        Dock = DockStyle.Fill
    };

    internal ResearchWindow(Uri site, string profile)
    {
        this.site = site;
        this.profile = profile;
        Text = "知衡投研";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        StartPosition = FormStartPosition.CenterScreen;
        var screen = Screen.FromPoint(Cursor.Position).WorkingArea;
        var scale = DeviceDpi / 96.0;
        Size = new Size(Math.Min((int)(1490 * scale), screen.Width),
                        Math.Min((int)(980 * scale), screen.Height));
        MinimumSize = new Size(Math.Min(700, screen.Width), Math.Min(480, screen.Height));
        if (screen.Width <= Width || screen.Height <= Height)
            WindowState = FormWindowState.Maximized;
        Controls.Add(browser);
        Controls.Add(loading);
        loading.BringToFront();
    }

    internal void Present()
    {
        if (WindowState == FormWindowState.Minimized)
            WindowState = FormWindowState.Normal;
        Activate();
        browser.Focus();
    }

    protected override async void OnShown(EventArgs e)
    {
        base.OnShown(e);
        try
        {
            var options = new CoreWebView2EnvironmentOptions { AreBrowserExtensionsEnabled = false };
            var environment = await CoreWebView2Environment.CreateAsync(null, profile, options);
            if (IsDisposed) return;
            await browser.EnsureCoreWebView2Async(environment);
            if (IsDisposed) return;
            var core = browser.CoreWebView2;
            core.Settings.AreHostObjectsAllowed = false;
            core.Settings.IsWebMessageEnabled = false;
            core.Settings.IsStatusBarEnabled = false;
            core.Settings.IsSwipeNavigationEnabled = false;
            core.Settings.IsGeneralAutofillEnabled = false;
            core.Settings.IsPasswordAutosaveEnabled = false;
            core.Settings.AreDevToolsEnabled = false;
            core.NavigationStarting += (_, nav) =>
            {
                if (!Uri.TryCreate(nav.Uri, UriKind.Absolute, out var dest)
                    || dest.GetLeftPart(UriPartial.Authority) != site.GetLeftPart(UriPartial.Authority)
                    || dest.UserInfo != "" || dest.AbsolutePath != "/")
                    nav.Cancel = true;
            };
            core.FrameNavigationStarting += (_, nav) => nav.Cancel = true;
            core.NewWindowRequested += (_, request) =>
            {
                request.Handled = true;
                if (!request.IsUserInitiated || !Uri.TryCreate(request.Uri, UriKind.Absolute, out var dest)
                    || dest.Scheme is not ("https" or "http") || dest.UserInfo != "" || dest.IsLoopback)
                    return;
                // No site outside the workspace runs inside this process.
                BeginInvoke(() => OpenBrowser(dest));
            };
            core.DownloadStarting += SaveExport;
            core.DocumentTitleChanged += (_, _) =>
            {
                if (core.DocumentTitle.Contains("知衡投研")) Text = core.DocumentTitle;
            };
            core.NavigationCompleted += (_, done) =>
            {
                if (done.IsSuccess)
                {
                    loading.Visible = false;
                    browser.Focus();
                }
                else if (done.WebErrorStatus != CoreWebView2WebErrorStatus.OperationCanceled)
                {
                    loading.Text = "未能连接本机服务。请关闭窗口，重新打开知衡投研。";
                    loading.Visible = true;
                }
            };
            core.Navigate(site.AbsoluteUri);
        }
        catch (Exception) when (IsDisposed || Disposing) { }
        catch (Exception)
        {
            // Browsers remain available when the native runtime is missing or blocked.
            OpenBrowser(site);
            Close();
        }
    }

    private void OpenBrowser(Uri url)
    {
        try { Process.Start(new ProcessStartInfo(url.AbsoluteUri) { UseShellExecute = true }); }
        catch (Exception) { MessageBox.Show(this, "无法打开浏览器，请检查默认浏览器设置。", "知衡投研"); }
    }

    private void SaveExport(object? sender, CoreWebView2DownloadStartingEventArgs e)
    {
        // Local CSV lists and plain-text research notes are the only supported downloads.
        var suffix = Path.GetExtension(e.ResultFilePath).ToLowerInvariant();
        if (suffix is not (".csv" or ".txt") ||
            !e.DownloadOperation.Uri.StartsWith("blob:" + site.AbsoluteUri, StringComparison.Ordinal))
        {
            e.Cancel = true;
            return;
        }
        var deferral = e.GetDeferral();
        e.Handled = true;
        BeginInvoke(() =>
        {
            try
            {
                using var save = new SaveFileDialog
                {
                    FileName = Path.GetFileName(e.ResultFilePath),
                    Filter = suffix == ".csv" ? "CSV 表格 (*.csv)|*.csv" : "文本简报 (*.txt)|*.txt",
                    DefaultExt = suffix.TrimStart('.'),
                    RestoreDirectory = true,
                    OverwritePrompt = true
                };
                if (save.ShowDialog(this) == DialogResult.OK &&
                    Path.GetExtension(save.FileName).Equals(suffix, StringComparison.OrdinalIgnoreCase))
                    e.ResultFilePath = save.FileName;
                else
                    e.Cancel = true;
            }
            catch (Exception) { e.Cancel = true; }
            finally { deferral.Complete(); }
        });
    }
}
