use crate::{chat_history::ChatMessage, model::web_request};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::{
    path::Path,
    sync::atomic::{AtomicUsize, Ordering},
    time::{Duration, Instant},
};
use tauri::{
    ipc::Channel,
    webview::{NewWindowResponse, PermissionResponse},
    AppHandle, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder,
};
use tokio::{
    sync::mpsc,
    time::{sleep, timeout},
};

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Source {
    title: String,
    url: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    icon: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    host: Option<String>,
}

fn public(url: &Url) -> bool {
    url.scheme() == "https"
        && url.username().is_empty()
        && url.password().is_none()
        && url.port().is_none()
        && url.domain().is_some_and(|name| {
            let domain = name.trim_end_matches('.');
            domain.contains('.')
                && ![
                    ".local",
                    ".localhost",
                    ".internal",
                    ".lan",
                    ".home",
                    ".localdomain",
                    ".onion",
                ]
                .iter()
                .any(|end| domain.ends_with(end))
        })
}

#[tauri::command]
pub fn open_search_source(url: String) -> Result<(), String> {
    let parsed = Url::parse(&url).map_err(|_| "INVALID_SOURCE")?;
    if !public(&parsed) {
        return Err("INVALID_SOURCE".into());
    }
    std::process::Command::new("/usr/bin/open")
        .arg(parsed.as_str())
        .spawn()
        .map(|_| ())
        .map_err(|_| "OPEN_FAILED".into())
}

struct Reader(WebviewWindow);
impl Drop for Reader {
    fn drop(&mut self) {
        let _ = self.0.destroy();
    }
}

async fn read(
    app: &AppHandle,
    url: Url,
    query: &str,
    search: bool,
    path: &Path,
    mut on_target: impl FnMut(&Url),
) -> Option<(Url, Value)> {
    static NEXT: AtomicUsize = AtomicUsize::new(1);
    if !public(&url) || !path.exists() {
        return None;
    }
    let label = format!("reader-{}", NEXT.fetch_add(1, Ordering::Relaxed));
    let allowed =
        move |url: &Url| public(url) && (!search || url.domain() == Some("www.google.com"));
    let mut last_url = url.clone();
    let reader = Reader(
        WebviewWindowBuilder::new(app, label, WebviewUrl::External(url))
            .visible(false)
            .focused(false)
            .incognito(true)
            .on_navigation(allowed)
            .on_new_window(|_, _| NewWindowResponse::Deny)
            .on_download(|_, _| false)
            .on_permission_request(|_, _| PermissionResponse::Deny)
            .build()
            .ok()?,
    );
    let js = format!("{}({search},{})", include_str!("read_web.js"), json!(query));
    let deadline = Instant::now() + Duration::from_secs(if search { 10 } else { 4 });
    while path.exists() && Instant::now() < deadline {
        sleep(Duration::from_millis(200)).await;
        if let Ok(current) = reader.0.url() {
            if current != last_url
                && allowed(&current)
                && current.domain() != Some("www.google.com")
            {
                on_target(&current);
                last_url = current;
            }
        }
        let (tx, mut rx) = mpsc::channel(1);
        reader
            .0
            .eval_with_callback(js.clone(), move |s| {
                let _ = tx.try_send(s);
            })
            .ok()?;
        let Ok(Some(raw)) = timeout(Duration::from_millis(500), rx.recv()).await else {
            continue;
        };
        let Ok(data) = serde_json::from_str::<Value>(&raw) else {
            continue;
        };
        if data.is_object() {
            let current = reader.0.url().ok()?;
            return allowed(&current).then_some((current, data));
        }
    }
    None
}

pub async fn search(
    app: &AppHandle,
    messages: &[ChatMessage],
    now: &str,
    progress: Channel<Value>,
    path: &Path,
) -> Result<(Option<String>, Vec<Source>), String> {
    let result = run(app, messages, now, &progress, path).await;
    if !path.is_file() {
        return Err("REPLY_STOPPED".into());
    }
    match result {
        Ok(pair) => {
            let _ = progress.send(json!({"stage":"done","sources":pair.1}));
            Ok(pair)
        }
        Err(_) => {
            let _ = progress.send(json!({"stage":"failed"}));
            Ok((Some(String::new()), Vec::new()))
        }
    }
}

async fn run(
    app: &AppHandle,
    messages: &[ChatMessage],
    now: &str,
    progress: &Channel<Value>,
    path: &Path,
) -> Result<(Option<String>, Vec<Source>), String> {
    let _ = progress.send(json!({"stage":"planning"}));
    let query = web_request(
        app,
        json!({"command":"plan_search","messages":messages,"now":now,"cancelPath":path}),
    )
    .await?;
    if query.is_empty() {
        return Ok((None, vec![]));
    }
    let mut url = Url::parse("https://www.google.com/search").unwrap();
    url.query_pairs_mut()
        .append_pair("q", &query)
        .append_pair("hl", "ko");
    let _ = progress.send(json!({"stage":"searching","query":query}));
    let (_, data) = read(app, url, &query, true, path, |_| {})
        .await
        .ok_or("SEARCH_FAILED")?;
    let hits: Vec<Source> =
        serde_json::from_value(data["hits"].clone()).map_err(|_| "NO_RESULTS")?;
    let mut sources: Vec<Source> = vec![];
    let mut pages = vec![];
    let started = Instant::now();
    for mut hit in hits.into_iter().take(10) {
        if !path.exists() || pages.len() == 5 || started.elapsed() >= Duration::from_secs(14) {
            break;
        }
        let Ok(url) = Url::parse(&hit.url) else {
            continue;
        };
        if !public(&url) || sources.iter().any(|s| s.url == hit.url) {
            continue;
        }
        hit.icon = hit
            .icon
            .filter(|s| s.len() < 12000 && s.starts_with("data:image/png;base64,"));
        hit.title = hit.title.chars().take(180).collect();
        let _ =
            progress.send(json!({"stage":"reading","query":query,"current":hit,"sources":sources}));
        let Some((target, article)) = read(app, url, &query, false, path, |target| {
            hit.url = target.to_string();
            hit.host = None;
            let _ = progress
                .send(json!({"stage":"reading","query":query,"current":hit,"sources":sources}));
        })
        .await
        else {
            continue;
        };
        let Some(content) = article["content"].as_str() else {
            continue;
        };
        if target.domain() == Some("www.google.com") && target.path() == "/url" {
            continue;
        }
        if !(300..=6000).contains(&content.chars().count())
            || sources.iter().any(|s| s.url == target.as_str())
        {
            continue;
        }
        let domain = target.host_str().unwrap_or_default().to_owned();
        hit.url = target.into();
        hit.host = None;
        if let Some(icon) = article["icon"]
            .as_str()
            .filter(|s| s.len() < 12000 && s.starts_with("data:image/png;base64,"))
        {
            hit.icon = Some(icon.to_owned());
        }
        if let Some(title) = article["title"].as_str().filter(|s| !s.is_empty()) {
            hit.title = title.chars().take(180).collect();
        }
        pages.push(json!({"content":content,"title":format!("{} ({})",hit.title,domain)}));
        sources.push(hit);
    }
    if pages.is_empty() || !path.exists() {
        return Err("NO_RESULTS".into());
    }
    let _ = progress.send(json!({"stage":"summarizing","query":query,"sources":sources}));
    let evidence = web_request(app,json!({"command":"summarize_web","question":messages.last().unwrap().content,"query":query,"pages":pages,"cancelPath":path})).await?;
    if evidence.trim().is_empty() {
        return Err("NO_EVIDENCE".into());
    }
    Ok((Some(evidence), sources))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn restrict_reader_urls() {
        for s in [
            "file:///etc/hosts",
            "https://127.1",
            "https://[::1]",
            "https://a.local.",
            "https://user@a.com",
            "https://a.com:8000",
            "http://a.com",
        ] {
            assert!(!public(&Url::parse(s).unwrap()));
        }
        assert!(public(&Url::parse("https://docs.python.org/3/").unwrap()));
    }
}
