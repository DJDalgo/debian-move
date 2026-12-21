// SPDX-License-Identifier: GPL-3.0-or-later
using System;
using System.IO;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Markup;
using System.Windows.Media;

namespace DebianMove {
    internal sealed partial class Assistant {
        readonly Window window;
        int page;
        Assessment report;
        FileStream iso;
        Ticket ticket;
        bool busy, completed;
        string notice = "";
        static Brush Paint(string hex) {
            var color = new SolidColorBrush((Color)ColorConverter.ConvertFromString("#" + hex));
            color.Freeze();
            return color;
        }
        T Find<T>(string name) where T : FrameworkElement { return (T)window.FindName(name); }
        internal Assistant() {
            using (var stream = typeof(Assistant).Assembly.GetManifestResourceStream("Window.xaml"))
                window = (Window)XamlReader.Load(stream);
            window.MaxHeight = SystemParameters.WorkArea.Height;
            window.MaxWidth = SystemParameters.WorkArea.Width;
            for (int i = 0; i < 4; i++) {
                int target = i;
                Find<Button>("Nav" + i).Click += delegate { if (!busy) { page = target; Render(); } };
            }
            Find<TextBlock>("Build").Text = Build.Label + "   ·   x64";
            window.Closing += (s, e) => {
                if (busy) {
                    e.Cancel = true;
                    Message("Please finish the current step before closing this window.", true);
                } else CloseIso();
            };
        }
        void Message(string text, bool warn = false) {
            var label = Find<TextBlock>("Status");
            label.Foreground = Paint(warn ? "9D3513" : "42536A");
            label.Text = text;
            label.Visibility = String.IsNullOrEmpty(text) ? Visibility.Collapsed : Visibility.Visible;
        }
        void Header(string section, string title, string intro) {
            Find<TextBlock>("Eyebrow").Text = section;
            Find<TextBlock>("Heading").Text = title;
            Find<TextBlock>("Intro").Text = intro;
        }
        void Card(Level level, string title, string detail, string badge = null) {
            string tag = badge ?? (level == Level.Ready ? "OK" : level == Level.Block ? "Check" : level == Level.Warning ? "Review" : "Info");
            var ink = Paint(level == Level.Ready ? "036751" : level == Level.Block ? "A52344" : level == Level.Warning ? "86480A" : "325994");
            var tint = Paint(level == Level.Ready ? "DEF6EC" : level == Level.Block ? "FFE9EF" : level == Level.Warning ? "FFF1D7" : "E8F0FC");
            var badgeBox = new Border {
                CornerRadius = new CornerRadius(6), Background = tint, VerticalAlignment = VerticalAlignment.Top,
                Width = 67, Margin = new Thickness(0, 0, 16, 0), Padding = new Thickness(2, 4, 2, 4),
                Child = new TextBlock { Text = tag, FontWeight = FontWeights.SemiBold, FontSize = 12,
                    Foreground = ink, TextAlignment = TextAlignment.Center }
            };
            var labels = new StackPanel();
            labels.Children.Add(new TextBlock { Text = title, FontSize = 15, FontWeight = FontWeights.SemiBold });
            labels.Children.Add(new TextBlock { Text = detail, Margin = new Thickness(0, 3, 0, 0),
                Foreground = Paint("485970"), LineHeight = 19, FontSize = 13 });
            var content = new DockPanel();
            content.Children.Add(badgeBox); content.Children.Add(labels);
            Find<StackPanel>("Cards").Children.Add(new Border {
                Background = Brushes.White, BorderBrush = Paint("DCE3EB"), BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(10), Margin = new Thickness(0,0,0,9), Padding = new Thickness(15,12,16,13),
                Child = content
            });
        }
        void Button(string text, Action run, bool primary = false, bool tool = false) {
            var button = new Button { Content = text };
            if (primary) {
                button.Background = button.BorderBrush = Paint("AD1447");
                button.Foreground = Brushes.White;
            }
            button.Click += delegate {
                if (busy) return;
                try { run(); } catch (Exception ex) { Failure(ex); }
            };
            Find<WrapPanel>(tool ? "Tools" : "Actions").Children.Add(button);
        }
        void Navigate(string text, int next, bool primary = true) {
            Button(text, delegate { page = next; Render(); }, primary);
        }
        void Render() {
            Find<StackPanel>("Cards").Children.Clear();
            Find<WrapPanel>("Actions").Children.Clear();
            Find<WrapPanel>("Tools").Children.Clear();
            Find<ScrollViewer>("Scroll").ScrollToHome();
            Message("");
            for (int i = 0; i < 4; i++) {
                var tab = Find<Button>("Nav" + i);
                tab.Background = i == page ? Paint("304563") : Brushes.Transparent;
                tab.Foreground = i == page ? Brushes.White : Paint("C7D4E7");
                tab.BorderBrush = i == page ? Paint("465F80") : Brushes.Transparent;
            }
            if (page == 1) Usb();
            else if (page == 2) BeforeBoot();
            else Check(page == 3);
            if (notice != "") { Message(notice, true); notice = ""; }
        }
        void Check(bool returning) {
            Header(returning ? "STEP 4 OF 4   /   AFTER INSTALLATION" : "STEP 1 OF 4   /   BEFORE INSTALLATION",
                returning ? "Check Windows before sharing files" : "Is this PC ready for Debian?",
                returning ? "Use this step after installing Debian. Let Windows finish checking the drive. AppBridge will check it again before connecting your folders."
                : "Start with a read-only check. Then scan the Windows drive before you install. Choose the space for Debian later on the USB.");
            if (ticket != null) {
                Card(Level.Info, "Windows reminder is on",
                    "This account will reopen this page after sign-in until you finish, cancel or reach the seven-day limit.");
                Button("Cancel reminder", Cancel, false, true);
            }
            if (report == null) {
                if (needsAdmin)
                    Card(Level.Info, "Finish checking this PC", "Windows needs more time or permission to read the drive. Allow Debian Move Check in the Windows prompt. This step makes no changes.", "01");
                else Card(Level.Info, "Check the system drive", "Review available space, encryption, startup settings and pending repairs. Windows may ask for administrator permission.", "01");
                if (returning)
                    Card(Level.Info, "Let Windows finish", "If a repair is needed, back up your files and schedule the check. Choose Windows after each restart until checks finish.", "02");
                else
                    Card(Level.Info, "Prepare a spare USB", "The full installer and Rufus are included in the Windows companion. You only need a spare USB of at least 4 GB.", "02");
                Card(Level.Info, returning ? "Finish in Debian" : "Return to Windows once",
                    returning ? "Choose Scan Windows. Once it passes, shut down fully. Start Debian if installed, or return to the USB if setup stopped after reserving space."
                    : "After installing Debian, sign into Windows once to finish checks. Fully shut down, turn the PC on and choose Debian.", "03");
                if (!needsAdmin) {
                    Button("Check as administrator", delegate { Inspect(true); });
                    Button(returning ? "Check Windows" : "Check this PC", delegate { Inspect(false); }, true);
                } else {
                    Button("Try basic check again", delegate { Inspect(false); });
                    Button("Check as administrator", delegate { Inspect(true); }, true);
                }
                return;
            }
            bool passed = ScanPassed(returning);
            foreach (var finding in report.Findings(returning)) Card(finding.Severity, finding.Name, finding.Text);
            if (report.SafeToCheck()) {
                if (report.FastStartup == true)
                    Button("Turn off Fast Startup & hibernation", delegate { Change("disable-fast-start"); },
                           report.Dirty == false && report.CheckPending == false);
                if (report.CheckPending == true) {
                    if (ticket == null) Button("Remind me after restart", delegate { Register("after-check"); }, false, true);
                    Button("Restart, then choose Windows", delegate { Power(true); }, true);
                } else {
                    if (report.Dirty == true) {
                        Button("Scan Windows", delegate { Change("scan"); }, false, true);
                        Button("Schedule a drive check", delegate { Change("schedule"); }, true);
                    } else if (returning && passed) {
                        Message("Windows checks passed. After shutdown, start Debian. If setup only reserved space, boot the USB again.");
                        Button("Shut down fully", delegate { Power(false); }, true);
                    } else if (!passed && report.Clear() && (returning || report.MayPrepare())) {
                        Button("Scan Windows", delegate { Change("scan"); }, true);
                    } else {
                        Button("Scan Windows", delegate { Change("scan"); }, false, true);
                    }
                }
            }
            if (report.Encrypted == null || report.Dirty == null || report.CheckPending == null)
                Button("Check as administrator", delegate { Inspect(true); }, true);
            else Button("Check again", delegate { Inspect(true); }, false, true);
            if (!returning && report.MayPrepare()) {
                Button("Estimate space to release", delegate { Change("estimate"); }, false, true);
                if (!passed)
                    Message("Choose Scan Windows to check for filesystem errors before installing. Keep your backup separate.");
                else if (completed) Navigate("Before you boot", 2);
                else Navigate("Make a USB", 1);
            }
            if (!returning && !report.MayPrepare())
                Message(report.Encrypted == null || report.Dirty == null || report.CheckPending == null
                    ? "Use Check as administrator to read the remaining details. This check makes no changes."
                    : report.CheckPending == true ? "Restart into Windows and let its drive checks finish. Reopen this app afterward."
                    : report.SafeToCheck() && report.Dirty == true ? "A Windows repair is required. Back up your files, then choose Schedule a drive check."
                    : report.SafeToCheck() && report.FastStartup == true ? "Turn off Fast Startup before sharing this drive. You can also use Windows Power Options."
                    : "Resolve the items marked Check or Review. The helper never disables encryption.", true);
            if (returning && report.SafeToCheck()) {
                if (report.CheckPending == true)
                    Message("Press W for Windows each time the menu appears until checks finish. Do not interrupt the drive check.", true);
                else if (report.Dirty == true)
                    Message("Save your work. Windows needs an offline repair. Schedule a drive check, then restart into Windows.", true);
                else if (report.FastStartup == true)
                    Message("Turn off Fast Startup and hibernation, then run Scan Windows.", true);
                else if (!passed && report.Clear())
                    Message("Windows is ready for the final check. Choose Scan Windows.");
            }
        }
        void Usb() {
            Header("STEP 2 OF 4   /   USB INSTALLER", "Make your installation USB",
                "Back up the USB first. Rufus will erase the selected device. Unplug other removable drives so it is easier to identify.");
            Card(iso == null ? Level.Info : Level.Ready, iso == null ? (Media.Bundled ? "Debian Move installer included" : "Choose the matching ISO") : "ISO verified",
                (iso == null ? Build.Label + " · SHA-256" : Path.GetFileName(iso.Name) + " · SHA-256") + "\n" + Build.IsoHash);
            Card(Level.Info, "Check the device in Rufus", "Choose your spare USB by its name and capacity. Confirm that Boot selection shows your verified ISO. Select Start.", "01");
            Card(Level.Warning, "Choose DD Image mode if asked", "Confirm erasing only that USB. Wait for READY in Rufus, then close it. Debian Move cannot verify a finished write from the Rufus exit code.", "02");
            Card(Level.Info, "Rufus 4.16 included", "Official Akeo Consulting build. The matching source and GPL license are included beside this app. No separate download required.");
            if (iso == null) {
                if (Media.Bundled) {
                    Message("The included image uses about 2.2 GB of temporary space on this PC. It is removed when you finish or close the app.");
                    Button("Use included installer", PrepareBuiltIn, true);
                } else {
                    Message("The sign-in copy is for checking Windows. Reopen the full companion to use the included installer.");
                    Button("Choose ISO", Choose, true);
                }
            }
            else {
                if (!temporary) Button("Change ISO", Choose, false, true);
                if (temporary) Button("Save ISO copy", SaveCopy, false, true);
                Button("Open Rufus", Launch, !completed);
                if (completed) Navigate("My USB is ready", 2);
            }
        }
        void BeforeBoot() {
            Header("STEP 3 OF 4   /   WINDOWS HANDOFF", "Before you boot from USB",
                (completed ? "USB prepared. " : "") + "Keep your PC connected to power. Make sure your separate backup opens and save any work before shutting down.");
            Card(Level.Info, "Boot your USB in UEFI mode", "Turn the PC back on. Use the boot menu key shown by your PC manufacturer and choose the UEFI entry for your USB.", "01");
            Card(Level.Info, "Install and follow the finish screen", "Review the storage plan, approve only the changes you understand and remove the USB when asked. After resizing, choose Restart into Windows.", "02");
            Card(ticket == null ? Level.Info : Level.Ready, ticket == null ? "Optional sign-in reminder" : "Sign-in reminder enabled",
                 ticket == null ? "Open this app automatically when you sign back in to Windows. You can also reopen it yourself and choose Verify Windows."
                 : "The reminder expires in seven days. It does not repair anything, change the boot order or restart the PC on its own.");
            if (ticket != null) Button("Cancel reminder", Cancel, false, true);
            if (report == null || !report.MayPrepare()) {
                Message("On the laptop where you plan to install, choose Check this PC and resolve any drive warnings.");
                Navigate("Check this PC", 0);
            } else if (!ScanPassed(false)) {
                Message("Choose Scan Windows on this laptop. A fresh scan is needed before starting the installer.");
                Button("Scan Windows", delegate { page = 0; Change("scan"); }, true);
            } else {
                if (ticket == null) Button("Enable reminder", delegate { Register("after-usb"); });
                Button("Shut down fully", delegate { Power(false); }, true);
            }
        }
    }
}
