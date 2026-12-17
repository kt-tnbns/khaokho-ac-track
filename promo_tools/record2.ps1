param([string]$Sun='76', [string]$Tag='recA', [int]$From=1, [int]$To=7, [double]$Dur=60, [string]$Layout='down')
$S='C:\Users\tangg\AppData\Local\hermes\cache\scratch'
$W="$S\work"
$APP='D:\SteamLibrary\steamapps\common\assettocorsa\apps\lua\kk_cinema'
$FF="$S\ffmpeg\ffmpeg.exe"
Add-Type @"
using System; using System.Runtime.InteropServices;
public class WN {
 [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
 [StructLayout(LayoutKind.Sequential)] public struct PT { public int X, Y; }
 [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
 [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
 [DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr h, out RECT r);
 [DllImport("user32.dll")] public static extern bool ClientToScreen(IntPtr h, ref PT p);
 [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
 [DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte sc, int f, int e);
 [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr a, int x, int y, int cx, int cy, uint f);
}
"@
[WN]::SetProcessDPIAware() | Out-Null
Set-Content "$APP\control.txt" 'idle' -NoNewline
Remove-Item "$APP\done.txt" -ErrorAction SilentlyContinue
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$S\aclaunch.ps1" -Layout $Layout -Sun $Sun -Tag $Tag -WaitS 200 | Select-Object -First 1
Start-Sleep 12
Set-Content "$APP\control.txt" "hold $From" -NoNewline
$p = Get-Process acs | Select-Object -First 1; $h = $p.MainWindowHandle
[WN]::keybd_event(0x12,0,0,0); [WN]::keybd_event(0x12,0,2,0)
[WN]::SetForegroundWindow($h) | Out-Null
[WN]::SetWindowPos($h, [IntPtr](-1), 0, 0, 0, 0, 0x0001 -bor 0x0002) | Out-Null   # topmost
$r = New-Object WN+RECT; [WN]::GetClientRect($h, [ref]$r) | Out-Null
$pt = New-Object WN+PT; [WN]::ClientToScreen($h, [ref]$pt) | Out-Null
$cw = $r.R - $r.L; $ch = $r.B - $r.T
"client $($pt.X),$($pt.Y) ${cw}x${ch}"
[WN]::SetCursorPos(5, 5) | Out-Null
Start-Sleep 15
$out = "$W\$Tag.mkv"
Remove-Item $out -ErrorAction SilentlyContinue
$rec = [double]$Dur + 5
$grab = "ddagrab=output_idx=0:framerate=60:draw_mouse=0:offset_x=$($pt.X):offset_y=$($pt.Y):video_size=${cw}x${ch}"
$fp = Start-Process -FilePath $FF -ArgumentList @('-hide_banner','-loglevel','error','-y','-f','lavfi','-i',$grab,'-t',"$rec",'-c:v','h264_nvenc','-preset','p5','-tune','hq','-rc','vbr','-cq','14','-b:v','0',$out) -PassThru -WindowStyle Hidden
Start-Sleep 2
Set-Content "$APP\control.txt" "play $From $To" -NoNewline
$fp.WaitForExit()
"ffmpeg exit $($fp.ExitCode)"
Get-Content "$APP\done.txt" -ErrorAction SilentlyContinue
[WN]::SetWindowPos($h, [IntPtr](-2), 0, 0, 0, 0, 0x0001 -bor 0x0002) | Out-Null
Get-Process acs -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep 3
"done"
