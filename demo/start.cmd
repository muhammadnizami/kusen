@echo off
rem Starts the demo in a window. It needs QEMU, and changes nothing in Windows.
rem The machine has no network. What happens in it is gone when the window closes.
rem DEMO_ACCEL, DEMO_DISPLAY and DEMO_OPTIONS are for tests.
setlocal
cd /d "%~dp0" || goto place
if not exist vmlinuz goto unpack
if not exist disk.qcow2 goto unpack
set "QEMU=%ProgramFiles%\qemu\qemu-system-x86_64.exe"
set "PARTS="
rem Without a drive and a folder, because QEMU does not find its own files in folders with foreign letters.
if exist qemu\qemu-system-x86_64.exe (
  set "QEMU=qemu\qemu-system-x86_64.exe"
  set "PARTS=-L qemu\share"
)
if not exist "%QEMU%" (
  echo QEMU was not found. Put it into the folder "qemu" next to this file, as the guide says.
  pause
  exit /b 1
)
if not exist programs mkdir programs || goto place
rem Temporary files go next to this file, not to drive C.
if not exist temporary mkdir temporary || goto place
set "TMP=temporary"
set "TEMP=temporary"
if not defined DEMO_ACCEL set "DEMO_ACCEL=tcg,thread=multi"
if not defined DEMO_DISPLAY set "DEMO_DISPLAY=gtk"
echo The demo is starting. The desktop appears after about a minute, because everything is calculated in software.
"%QEMU%" %PARTS% -name "Demo" -machine q35 -accel %DEMO_ACCEL% -cpu max -smp 4 -m 2048 -no-reboot -nic none ^
  -vga none -device virtio-vga,xres=1280,yres=800 -device virtio-tablet-pci -device virtio-keyboard-pci -display %DEMO_DISPLAY% ^
  -kernel vmlinuz -initrd initrd.img -append "root=/dev/vda rw quiet console=ttyS0" ^
  -drive file=disk.qcow2,format=qcow2,if=none,id=disk,snapshot=on -device virtio-blk-pci,drive=disk ^
  -drive file=fat:programs,format=raw,if=none,id=programs,readonly=on -device virtio-blk-pci,drive=programs,serial=programs ^
  -serial file:console.log %DEMO_OPTIONS%
if not "%errorlevel%"=="0" (
  echo The demo stopped because of a problem. Its messages are above and in console.log.
  pause
  exit /b 1
)
exit /b 0

:unpack
echo Parts of the demo are missing. If this is inside a ZIP file, unpack the whole file first.
pause
exit /b 1

:place
echo The demo cannot write here. Put its folder on a drive of this PC, for example on D:.
pause
exit /b 1
