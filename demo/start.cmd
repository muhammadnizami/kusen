@echo off
rem Starts the demo in a window. It needs QEMU, and changes nothing in Windows.
rem The machine has no network. What happens in it is gone when the window closes.
setlocal
cd /d "%~dp0"
set "QEMU=%ProgramFiles%\qemu\qemu-system-x86_64.exe"
if exist "%~dp0qemu\qemu-system-x86_64.exe" set "QEMU=%~dp0qemu\qemu-system-x86_64.exe"
if not exist "%QEMU%" (
  echo QEMU was not found. Install it first, or put it into the folder "qemu" next to this file.
  pause
  exit /b 1
)
rem Temporary files go next to this file, not to drive C.
if not exist temporary mkdir temporary
set "TMP=%~dp0temporary"
set "TEMP=%~dp0temporary"
if not defined DEMO_ACCEL set "DEMO_ACCEL=tcg,thread=multi"
if not defined DEMO_DISPLAY set "DEMO_DISPLAY=gtk"
echo The demo is starting. The desktop appears after a while, because everything is calculated in software.
"%QEMU%" -name "Demo" -machine q35 -accel %DEMO_ACCEL% -cpu max -smp 4 -m 2048 -no-reboot -nic none ^
  -vga none -device virtio-vga,xres=1280,yres=800 -device virtio-tablet-pci -device virtio-keyboard-pci -display %DEMO_DISPLAY% ^
  -kernel vmlinuz -initrd initrd.img -append "root=/dev/vda rw quiet console=ttyS0" ^
  -drive file=disk.qcow2,format=qcow2,if=none,id=disk,snapshot=on -device virtio-blk-pci,drive=disk ^
  -drive file=fat:programs,format=raw,if=none,id=programs,readonly=on -device virtio-blk-pci,drive=programs,serial=programs ^
  -serial file:console.log %DEMO_OPTIONS%
if errorlevel 1 pause
