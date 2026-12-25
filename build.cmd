@echo off
setlocal
pushd "%~dp0"
set "FX=%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319"
if not exist "%FX%\csc.exe" set "FX=%SystemRoot%\Microsoft.NET\Framework\v4.0.30319"
if not exist bin mkdir bin
set "CSC=/nologo /langversion:5 /codepage:65001 /optimize+ /warn:4 /platform:anycpu /lib:%FX%\WPF /reference:PresentationCore.dll,PresentationFramework.dll,WindowsBase.dll,System.Xaml.dll,System.Runtime.Serialization.dll,System.Windows.Forms.dll,System.Drawing.dll /resource:src\Island.xaml,Island.xaml"
"%FX%\csc.exe" %CSC% /target:winexe /win32icon:assets\IslandNote.ico /win32manifest:src\app.manifest /out:bin\IslandNote.exe src\*.cs
if errorlevel 1 goto fail
echo Built bin\IslandNote.exe
if /i not "%~1"=="test" goto done
"%FX%\csc.exe" %CSC% /target:exe /main:IslandNote.Tests /out:bin\Tests.exe src\*.cs tests\*.cs
if errorlevel 1 goto fail
bin\Tests.exe
if errorlevel 1 goto fail
:done
popd
exit /b 0
:fail
popd
exit /b 1
