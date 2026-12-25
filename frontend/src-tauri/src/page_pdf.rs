//! Writes the page, as it would be printed, to a PDF file without a dialog.
//!
//! macOS only. Elsewhere the app opens the print dialog instead.

use objc::runtime::{Object, NO};
use objc::{class, msg_send, sel, sel_impl};
use std::ffi::CString;
use std::path::Path;
use std::time::{Duration, Instant};

#[repr(C)]
#[derive(Copy, Clone)]
struct Size {
    width: f64,
    height: f64,
}

#[repr(C)]
#[derive(Copy, Clone)]
struct Rect {
    x: f64,
    y: f64,
    size: Size,
}

const A4: Size = Size { width: 595.28, height: 841.89 };
const LONGEST_WAIT: Duration = Duration::from_secs(60);

#[link(name = "AppKit", kind = "framework")]
extern "C" {
    static NSPrintSaveJob: *mut Object;
    static NSPrintJobSavingURL: *mut Object;
}

/// Start writing the page in *webview* to *file*. Call it on the main thread;
/// it returns at once, and [`finished`] waits for the file.
///
/// # Safety
/// *webview* must be a live `WKWebView` that is in a window.
pub unsafe fn begin(webview: *mut Object, file: &Path) -> Result<(), String> {
    let path = file.to_str().and_then(|path| CString::new(path).ok());
    let path = path.ok_or("The temporary folder has an unusual name.")?;
    let window: *mut Object = msg_send![webview, window];
    if window.is_null() {
        return Err("The page is not in a window.".into());
    }
    let text: *mut Object = msg_send![class!(NSString), stringWithUTF8String: path.as_ptr()];
    let url: *mut Object = msg_send![class!(NSURL), fileURLWithPath: text];

    // A copy: the shared one is what the print dialog starts from.
    let shared: *mut Object = msg_send![class!(NSPrintInfo), sharedPrintInfo];
    let info: *mut Object = msg_send![shared, copy];
    let _: () = msg_send![info, setPaperSize: A4];
    // The page's own style sheet sets the margins.
    let _: () = msg_send![info, setTopMargin: 0.0f64];
    let _: () = msg_send![info, setRightMargin: 0.0f64];
    let _: () = msg_send![info, setBottomMargin: 0.0f64];
    let _: () = msg_send![info, setLeftMargin: 0.0f64];
    let _: () = msg_send![info, setJobDisposition: NSPrintSaveJob];
    let settings: *mut Object = msg_send![info, dictionary];
    let _: () = msg_send![settings, setObject: url forKey: NSPrintJobSavingURL];

    let print: *mut Object = msg_send![webview, printOperationWithPrintInfo: info];
    let _: () = msg_send![info, release];
    if print.is_null() {
        return Err("The page could not be printed.".into());
    }
    let _: () = msg_send![print, setShowsPrintPanel: NO];
    let _: () = msg_send![print, setShowsProgressPanel: NO];
    // Without a size WebKit lays the page out on no paper at all.
    let view: *mut Object = msg_send![print, view];
    let _: () = msg_send![view, setFrame: Rect { x: 0.0, y: 0.0, size: A4 }];
    let none: *mut Object = std::ptr::null_mut();
    let _: () = msg_send![print, runOperationModalForWindow: window
        delegate: none
        didRunSelector: std::ptr::null::<std::ffi::c_void>()
        contextInfo: std::ptr::null_mut::<std::ffi::c_void>()];
    Ok(())
}

fn is_whole(pdf: &[u8]) -> bool {
    let end = &pdf[pdf.len().saturating_sub(16)..];
    pdf.starts_with(b"%PDF-") && end.windows(5).any(|part| part == b"%%EOF")
}

/// Wait until *file* is written, and return what is in it. Blocks.
pub fn finished(file: &Path) -> Result<Vec<u8>, String> {
    let start = Instant::now();
    while start.elapsed() < LONGEST_WAIT {
        match std::fs::read(file) {
            Ok(pdf) if is_whole(&pdf) => return Ok(pdf),
            _ => std::thread::sleep(Duration::from_millis(100)),
        }
    }
    Err("The PDF took too long to make.".into())
}

#[cfg(test)]
mod tests {
    use super::is_whole;

    #[test]
    fn a_pdf_is_whole_only_with_its_ending() {
        assert!(is_whole(b"%PDF-1.4 text %%EOF\n"));
        assert!(!is_whole(b"%PDF-1.4 text"));
        assert!(!is_whole(b"text %%EOF"));
        assert!(!is_whole(b""));
    }
}
