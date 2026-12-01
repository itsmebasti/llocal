# A Windows notification under llocal's own name and icon. Windows shows a toast as an app's only when a Start Menu
# shortcut carries that app's AppUserModelID, so the shortcut is created on first use (it also puts llocal into the
# Start menu). Title, text, icon and shortcut target come in as environment variables from app/notify.py.
$ErrorActionPreference = 'Stop'
$aumid = 'llocal'
$shortcut = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\llocal.lnk'

if (-not (Test-Path -LiteralPath $shortcut)) {
  $code = @'
using System;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Text;
namespace Llocal {
  [ComImport, Guid("00021401-0000-0000-C000-000000000046")] public class CShellLink {}
  [ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("000214F9-0000-0000-C000-000000000046")]
  public interface IShellLinkW {
    void GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszFile, int cch, IntPtr pfd, uint fFlags);
    void GetIDList(out IntPtr ppidl);
    void SetIDList(IntPtr pidl);
    void GetDescription([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszName, int cch);
    void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string pszName);
    void GetWorkingDirectory([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszDir, int cch);
    void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string pszDir);
    void GetArguments([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszArgs, int cch);
    void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string pszArgs);
    void GetHotkey(out short pwHotkey);
    void SetHotkey(short wHotkey);
    void GetShowCmd(out int piShowCmd);
    void SetShowCmd(int iShowCmd);
    void GetIconLocation([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszIconPath, int cch, out int piIcon);
    void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string pszIconPath, int iIcon);
    void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string pszPathRel, uint dwReserved);
    void Resolve(IntPtr hwnd, uint fFlags);
    void SetPath([MarshalAs(UnmanagedType.LPWStr)] string pszFile);
  }
  [StructLayout(LayoutKind.Sequential, Pack = 4)]
  public struct PropertyKey { public Guid fmtid; public uint pid; public PropertyKey(Guid f, uint p) { fmtid = f; pid = p; } }
  [StructLayout(LayoutKind.Explicit)]
  public struct PropVariant { [FieldOffset(0)] public ushort vt; [FieldOffset(8)] public IntPtr p; }
  [ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")]
  public interface IPropertyStore {
    void GetCount(out uint count);
    void GetAt(uint index, out PropertyKey key);
    void GetValue(ref PropertyKey key, out PropVariant value);
    void SetValue(ref PropertyKey key, ref PropVariant value);
    void Commit();
  }
  public static class Shortcut {
    public static void Create(string path, string target, string arguments, string workdir, string icon, string aumid) {
      var link = (IShellLinkW)new CShellLink();
      link.SetPath(target);
      link.SetArguments(arguments);
      link.SetWorkingDirectory(workdir);
      link.SetIconLocation(icon, 0);
      var store = (IPropertyStore)link;
      var key = new PropertyKey(new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), 5);
      var value = new PropVariant();
      value.vt = 31;
      value.p = Marshal.StringToCoTaskMemUni(aumid);
      store.SetValue(ref key, ref value);
      store.Commit();
      ((IPersistFile)link).Save(path, true);
      Marshal.FreeCoTaskMem(value.p);
    }
  }
}
'@
  Add-Type -TypeDefinition $code
  [Llocal.Shortcut]::Create($shortcut, $env:LLOCAL_TARGET, $env:LLOCAL_ARGS, $env:LLOCAL_WORKDIR, $env:LLOCAL_ICON_ICO, $aumid)
}

[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
[void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]
$title = [System.Security.SecurityElement]::Escape($env:LLOCAL_TITLE)
$text = [System.Security.SecurityElement]::Escape($env:LLOCAL_TEXT)
$icon = 'file:///' + ($env:LLOCAL_ICON_PNG -replace '\\', '/')
$document = New-Object Windows.Data.Xml.Dom.XmlDocument
$launch = [System.Security.SecurityElement]::Escape($env:LLOCAL_LAUNCH)
$open = if ($launch) { " launch='$launch' activationType='protocol'" } else { '' }
$document.LoadXml("<toast$open><visual><binding template='ToastGeneric'><image placement='appLogoOverride' src='$icon'/><text>$title</text><text>$text</text></binding></visual></toast>")
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($aumid).Show((New-Object Windows.UI.Notifications.ToastNotification -ArgumentList $document))
