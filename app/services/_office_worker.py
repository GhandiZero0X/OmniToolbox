"""
Subprocess worker terisolasi untuk konversi Microsoft Office COM (Windows).

Dipanggil via:
    python -m app.services._office_worker <word|excel|ppt> <input_path> <output_path>

Menjalankan Office di proses terpisah memungkinkan timeout yang tegas dan
pembersihan PID (taskkill) bila Word/Excel/PowerPoint hang menampilkan dialog.
"""
import gc
import sys
from pathlib import Path


def _emit_office_pid(app) -> None:
    try:
        import win32process

        hwnd = int(app.Hwnd)
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        if pid:
            print(f"OFFICE_PID:{pid}", flush=True)
    except Exception:  # noqa: BLE001
        pass


def _convert_word(src: Path, dst: Path) -> None:
    import pythoncom
    import win32com.client

    pythoncom.CoInitialize()
    word = None
    doc = None
    try:
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0
        _emit_office_pid(word)

        doc = word.Documents.Open(
            str(src),
            ConfirmConversions=False,
            ReadOnly=True,
            AddToRecentFiles=False,
            PasswordDocument="",
            Revert=False,
        )
        dst.unlink(missing_ok=True)
        # 17 = wdFormatPDF
        doc.SaveAs2(str(dst), FileFormat=17)
    finally:
        if doc is not None:
            try:
                doc.Close(False)
            except Exception:  # noqa: BLE001
                pass
        if word is not None:
            try:
                word.Quit()
            except Exception:  # noqa: BLE001
                pass
        doc = None
        word = None
        gc.collect()
        try:
            pythoncom.CoUninitialize()
        except Exception:  # noqa: BLE001
            pass


def _convert_excel(src: Path, dst: Path) -> None:
    import pythoncom
    import win32com.client

    pythoncom.CoInitialize()
    excel = None
    wb = None
    try:
        excel = win32com.client.DispatchEx("Excel.Application")
        excel.Visible = False
        excel.DisplayAlerts = False
        # 3 = msoAutomationSecurityForceDisable (nonaktifkan macro)
        try:
            excel.AutomationSecurity = 3
        except Exception:  # noqa: BLE001
            pass
        _emit_office_pid(excel)

        wb = excel.Workbooks.Open(
            str(src),
            UpdateLinks=0,
            ReadOnly=True,
            Password="",
            IgnoreReadOnlyRecommended=True,
        )
        dst.unlink(missing_ok=True)
        # 0 = xlTypePDF
        wb.ExportAsFixedFormat(0, str(dst))
    finally:
        if wb is not None:
            try:
                wb.Close(False)
            except Exception:  # noqa: BLE001
                pass
        if excel is not None:
            try:
                excel.Quit()
            except Exception:  # noqa: BLE001
                pass
        wb = None
        excel = None
        gc.collect()
        try:
            pythoncom.CoUninitialize()
        except Exception:  # noqa: BLE001
            pass


def _convert_ppt(src: Path, dst: Path) -> None:
    import pythoncom
    import win32com.client

    pythoncom.CoInitialize()
    ppt = None
    pres = None
    try:
        ppt = win32com.client.DispatchEx("PowerPoint.Application")
        try:
            hwnd = getattr(ppt, "HWND", None)
            if hwnd:
                import win32process

                _, pid = win32process.GetWindowThreadProcessId(int(hwnd))
                if pid:
                    print(f"OFFICE_PID:{pid}", flush=True)
        except Exception:  # noqa: BLE001
            pass

        pres = ppt.Presentations.Open(
            str(src),
            ReadOnly=True,
            Untitled=False,
            WithWindow=False,
        )
        dst.unlink(missing_ok=True)
        # 32 = ppSaveAsPDF
        pres.SaveAs(str(dst), 32)
    finally:
        if pres is not None:
            try:
                pres.Close()
            except Exception:  # noqa: BLE001
                pass
        if ppt is not None:
            try:
                ppt.Quit()
            except Exception:  # noqa: BLE001
                pass
        pres = None
        ppt = None
        gc.collect()
        try:
            pythoncom.CoUninitialize()
        except Exception:  # noqa: BLE001
            pass


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] == "--office-worker":
        args = args[1:]
    if len(args) != 3:
        print("Usage: _office_worker <word|excel|ppt> <input> <output>", file=sys.stderr)
        return 2

    kind, src_raw, dst_raw = args[0].lower(), args[1], args[2]
    src = Path(src_raw).resolve()
    dst = Path(dst_raw).resolve()

    if kind == "word":
        _convert_word(src, dst)
    elif kind == "excel":
        _convert_excel(src, dst)
    elif kind == "ppt":
        _convert_ppt(src, dst)
    else:
        print(f"Unknown kind: {kind}", file=sys.stderr)
        return 2

    if not dst.exists() or dst.stat().st_size == 0:
        print("Office did not produce a non-empty PDF.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001
        print(str(exc), file=sys.stderr)
        sys.exit(1)
