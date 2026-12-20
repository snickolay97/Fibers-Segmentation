using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("SoLoData")]
[assembly: AssemblyProduct("SoLoData")]
[assembly: AssemblyVersion("@@VERSION@@.0")]
[assembly: AssemblyFileVersion("@@VERSION@@.0")]

internal static class SoLoDataLauncher
{
    [STAThread]
    private static int Main(string[] args)
    {
        bool smokeTest = args.Length == 1 && args[0] == "--smoke-test";
        if (args.Length != 0 && !smokeTest)
            return 2;

        try
        {
            string root = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "packages", "@@RUNTIME@@");
            string localData = Environment.GetEnvironmentVariable("LOCALAPPDATA");
            if (String.IsNullOrEmpty(localData))
                localData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            var start = new ProcessStartInfo {
                FileName = Path.Combine(root, "runtime", "python.exe"),
                Arguments = smokeTest ? "-B app.py --smoke-test" : "-B app.py",
                WorkingDirectory = Path.Combine(root, "app"),
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardError = true
            };
            start.EnvironmentVariables["SOLODATA_PILOT_USER_DATA"] = Path.Combine(localData, "SoLoData", "UserData");
            start.EnvironmentVariables["SOLODATA_PILOT_LAUNCHER"] = Assembly.GetExecutingAssembly().Location;

            using (var active = new Mutex(false, "SoLoDataDesktopActive"))
            using (Process child = Process.Start(start))
            {
                string reportedError = child.StandardError.ReadToEnd();
                child.WaitForExit();
                if (child.ExitCode != 0 && reportedError.Length != 0)
                    ReportError(reportedError, smokeTest);
                return child.ExitCode;
            }
        }
        catch (Exception error)
        {
            ReportError(error.Message, smokeTest);
            return 1;
        }
    }

    private static void ReportError(string detail, bool smokeTest)
    {
        if (smokeTest)
        {
            Console.Error.WriteLine(detail);
            return;
        }

        string message;
        switch (CultureInfo.CurrentUICulture.TwoLetterISOLanguageName)
        {
            case "ru": message = "Не удалось запустить SoLoData."; break;
            case "he": message = "לא ניתן להפעיל את SoLoData."; break;
            default: message = "SoLoData could not start."; break;
        }
        detail = detail.Trim();
        if (detail.Length > 3000)
            detail = detail.Substring(detail.Length - 3000);
        MessageBox.Show(message + "\n\n" + detail, "SoLoData", MessageBoxButtons.OK, MessageBoxIcon.Error);
    }
}
