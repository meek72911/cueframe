//! Only serve handles opened for the last local take. No caller-provided file paths.
use serde_json::Value;
use std::{
    fs::{self, File},
    io::{Read, Seek, SeekFrom},
    path::Path,
    sync::Mutex,
};
use tiny_http::{Header, Request, Response};
#[derive(Default)]
pub struct Playback(Mutex<Vec<Option<File>>>);
fn range(bytes: u64, s: &str) -> Option<(u64, u64)> {
    if bytes == 0 {
        return None;
    }
    let (start, end) = s.strip_prefix("bytes=")?.split_once('-')?;
    if start.is_empty() {
        let suffix = end.parse::<u64>().ok()?;
        return (suffix > 0).then_some((bytes.saturating_sub(suffix), bytes - 1));
    }
    let a = start.parse::<u64>().ok()?;
    let b = if end.is_empty() {
        bytes - 1
    } else {
        end.parse::<u64>().ok()?.min(bytes - 1)
    };
    (a <= b).then_some((a, b))
}
fn h(k: &str, v: &str) -> Header {
    Header::from_bytes(k, v).unwrap()
}
impl Playback {
    pub fn update(&self, root: &Path, report: &Value) {
        let Ok(dir) = fs::canonicalize(root) else {
            return;
        };
        let Some(files) = report["files"].as_array() else {
            return;
        };
        let slots = files
            .iter()
            .take(4)
            .map(|f| {
                let path = fs::canonicalize(f["path"].as_str()?).ok()?;
                if !path.starts_with(&dir)
                    || f["exists"] != true
                    || !path.extension()?.eq_ignore_ascii_case("mp4")
                {
                    return None;
                }
                let file = File::open(path).ok()?;
                file.metadata().ok()?.is_file().then_some(file)
            })
            .collect();
        *self.0.lock().unwrap() = slots;
    }
    pub fn serve(&self, req: Request, index: usize) {
        let Some(file) = self
            .0
            .lock()
            .unwrap()
            .get(index)
            .and_then(|f| f.as_ref()?.try_clone().ok())
        else {
            let _ = req.respond(Response::empty(404));
            return;
        };
        let size = file.metadata().map_or(0, |s| s.len());
        let requested = req
            .headers()
            .iter()
            .find(|x| x.field.equiv("Range"))
            .map(|x| x.value.as_str());
        let Some((start, end)) =
            requested.map_or_else(|| size.checked_sub(1).map(|e| (0, e)), |r| range(size, r))
        else {
            let _ = req.respond(
                Response::empty(416).with_header(h("Content-Range", &format!("bytes */{size}"))),
            );
            return;
        };
        let count = end - start + 1;
        let mut headers = vec![
            h("Content-Type", "video/mp4"),
            h("Cache-Control", "no-store"),
            h("Accept-Ranges", "bytes"),
            h("X-Content-Type-Options", "nosniff"),
            h("Cross-Origin-Resource-Policy", "same-origin"),
        ];
        if requested.is_some() {
            headers.push(h("Content-Range", &format!("bytes {start}-{end}/{size}")))
        }
        let status = if requested.is_some() { 206 } else { 200 };
        // One independent OS read at a time per request. A clone shares its underlying seek pointer.
        std::thread::spawn(move || {
            let media = Reader { file, pos: start }.take(count);
            let _ = req.respond(Response::new(
                tiny_http::StatusCode(status),
                headers,
                media,
                Some(count as usize),
                None,
            ));
        });
    }
}
struct Reader {
    file: File,
    pos: u64,
}
impl Read for Reader {
    fn read(&mut self, buf: &mut [u8]) -> std::io::Result<usize> {
        // Windows seek_read updates the shared file pointer. Synchronize seeks with reads.
        static ACCESS: Mutex<()> = Mutex::new(());
        let _guard = ACCESS.lock().unwrap();
        self.file.seek(SeekFrom::Start(self.pos))?;
        let n = self.file.read(buf)?;
        self.pos += n as u64;
        Ok(n)
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn partial_reads() {
        assert_eq!(range(100, "bytes=7-"), Some((7, 99)));
        assert_eq!(range(100, "bytes=-4"), Some((96, 99)));
        assert_eq!(range(100, "bytes=1-3"), Some((1, 3)));
        assert_eq!(range(100, "bytes=101-"), None);
        assert_eq!(range(100, "bytes=0-1,5-10"), None);
    }
}
